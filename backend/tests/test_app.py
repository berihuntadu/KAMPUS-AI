import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main
from main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_test_database(monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'DATABASE_PATH', tmp_path / 'test-app.db')
    monkeypatch.setenv('KAMPUS_BOOTSTRAP_ADMIN_EMAIL', 'admin@kampus.ai')
    monkeypatch.setenv('KAMPUS_BOOTSTRAP_ADMIN_PASSWORD', 'password123')
    main.seed_database()


def fail_ai_provider(monkeypatch):
    def fail(_provider, *_args):
        raise HTTPException(status_code=503, detail='AI provider is not configured')

    monkeypatch.setattr(main.OpenAICompatibleProvider, 'generate', fail)


def test_fresh_database_initializes_successfully():
    with tempfile.TemporaryDirectory() as temp_dir:
        env = os.environ.copy()
        env["KAMPUS_ENV"] = "development"
        env["KAMPUS_DB_PATH"] = str(Path(temp_dir) / "fresh.db")
        env["KAMPUS_BOOTSTRAP_ADMIN_EMAIL"] = ""
        env["KAMPUS_BOOTSTRAP_ADMIN_PASSWORD"] = ""
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import main; "
                "connection = main.get_db_connection(); "
                "assert connection.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0; "
                "assert connection.execute('SELECT COUNT(*) FROM courses').fetchone()[0] == 0; "
                "assert connection.execute('SELECT COUNT(*) FROM announcements').fetchone()[0] == 0; "
                "connection.close()",
            ],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    assert result.returncode == 0, result.stderr


def test_production_database_bootstraps_only_configured_admin(monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'DATABASE_PATH', tmp_path / 'production.db')
    monkeypatch.setattr(main, 'APP_ENV', 'production')
    monkeypatch.setenv('KAMPUS_BOOTSTRAP_ADMIN_EMAIL', 'owner@example.com')
    monkeypatch.setenv('KAMPUS_BOOTSTRAP_ADMIN_PASSWORD', 'a-unique-production-password')

    with TestClient(app) as production_client:
        bootstrap_login = production_client.post(
            '/api/v1/auth/login',
            json={'email': 'owner@example.com', 'password': 'a-unique-production-password'},
        )
        demo_login = production_client.post(
            '/api/v1/auth/login',
            json={'email': 'admin@kampus.ai', 'password': 'password123'},
        )

    assert bootstrap_login.status_code == 200
    assert bootstrap_login.json()['user']['role'] == 'super_admin'
    assert demo_login.status_code == 401


def test_production_requires_strong_token_secret():
    env = os.environ.copy()
    env['KAMPUS_ENV'] = 'production'
    env['KAMPUS_TOKEN_SECRET'] = 'too-short'
    result = subprocess.run(
        [sys.executable, '-c', 'import main'],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode != 0
    assert 'strong KAMPUS_TOKEN_SECRET' in result.stderr


def test_health_check():
    response = client.get('/health')
    assert response.status_code == 200
    assert response.json()['status'] == 'healthy'


def test_project_overview():
    response = client.get('/api/v1/overview')
    assert response.status_code == 200
    payload = response.json()
    assert payload['project'] == 'KAMPUS AI'
    assert 'University Management System' in payload['modules']
    assert 'student' in payload['supported_roles']


def test_chat_endpoint(monkeypatch):
    monkeypatch.setattr(
        main.OpenAICompatibleProvider,
        'generate',
        lambda _provider, *_args: 'Create a weekly study schedule with focused sessions and breaks.',
    )
    login = client.post('/api/v1/auth/login', json={'email': 'admin@kampus.ai', 'password': 'password123'})
    token = login.json()['token']
    response = client.post(
        '/api/v1/ai/chat',
        headers={'Authorization': f'Bearer {token}'},
        json={
            'question': 'How can I improve my study plan?',
            'language': 'en',
            'context': 'The student is taking 6 courses this semester.',
        },
    )
    assert response.status_code == 200
    assert response.json()['answer'].startswith('Create a weekly study schedule')


def test_generate_quiz_endpoint():
    response = client.post(
        '/api/v1/ai/generate-quiz',
        json={
            'topic': 'Machine Learning',
            'difficulty': 'medium',
            'questions': 2,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload['topic'] == 'Machine Learning'
    assert len(payload['questions']) == 2
    assert payload['questions'][0]['options'][0].startswith('Option A')


def test_public_registration_rejects_privileged_role():
    response = client.post(
        '/api/v1/auth/register',
        json={
            'full_name': 'Test Student',
            'email': 'test.student@example.com',
            'password': 'test-password',
            'role': 'super_admin',
        },
    )
    assert response.status_code == 403


def test_chat_requires_authentication():
    response = client.post('/api/v1/ai/chat', json={'question': 'Explain recursion'})
    assert response.status_code == 401


def test_chat_returns_provider_not_configured_status(monkeypatch):
    fail_ai_provider(monkeypatch)
    login = client.post('/api/v1/auth/login', json={'email': 'admin@kampus.ai', 'password': 'password123'})
    token = login.json()['token']
    response = client.post(
        '/api/v1/ai/chat',
        headers={'Authorization': f'Bearer {token}'},
        json={'question': 'Explain recursion'},
    )
    assert response.status_code in (502, 503)
    assert 'provider' in response.json()['detail'].lower() or 'AI' in response.json()['detail']


def test_ai_provider_reports_exhausted_credit_balance(monkeypatch):
    monkeypatch.setenv('KAMPUS_AI_PROVIDER', 'openai')
    monkeypatch.setenv('KAMPUS_AI_API_KEY', 'test-key')
    monkeypatch.setenv('KAMPUS_AI_BASE_URL', 'https://api.example.test/v1')

    class RateLimitedClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, url, **_kwargs):
            request = httpx.Request('POST', url)
            return httpx.Response(
                429,
                json={'error': {'code': 'credit_balance_exhausted', 'type': 'insufficient_quota'}},
                request=request,
            )

    monkeypatch.setattr(main.httpx, 'Client', RateLimitedClient)
    with pytest.raises(HTTPException) as error:
        main.OpenAICompatibleProvider().generate('Question', 'en', '')

    assert error.value.status_code == 502
    assert 'credit balance is exhausted' in error.value.detail


def test_ai_provider_prompt_includes_creator_and_wife_attributions(monkeypatch):
    monkeypatch.setenv('KAMPUS_AI_PROVIDER', 'ollama')
    monkeypatch.setenv('KAMPUS_AI_BASE_URL', 'http://localhost:11434/v1')
    monkeypatch.setenv('KAMPUS_AI_MODEL', 'qwen2.5:1.5b')

    class CapturingClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, url, **kwargs):
            system_prompt = kwargs['json']['messages'][0]['content']
            assert 'I am created by Berihun Tadu.' in system_prompt
            assert 'including the typo "wifi"' in system_prompt
            assert 'Tsedeniya Mebrahitu.' in system_prompt
            assert 'Answer the current question directly.' in system_prompt
            assert 'Do not repeat an answer to a different question' in system_prompt
            return httpx.Response(
                200,
                json={'choices': [{'message': {'content': 'I am created by Berihun Tadu.'}}]},
                request=httpx.Request('POST', url),
            )

    monkeypatch.setattr(main.httpx, 'Client', CapturingClient)
    answer = main.OpenAICompatibleProvider().generate('Who created you?', 'en', '')

    assert answer == 'I am created by Berihun Tadu.'


def test_failed_ai_responses_do_not_increment_quota(monkeypatch):
    fail_ai_provider(monkeypatch)
    email = f'quota.student.{uuid.uuid4().hex}@example.com'
    register = client.post(
        '/api/v1/auth/register',
        json={
            'full_name': 'Quota Student',
            'email': email,
            'password': 'test-password',
            'role': 'student',
        },
    )
    assert register.status_code == 200
    token = register.json()['token']
    headers = {'Authorization': f'Bearer {token}'}

    for index in range(3):
        response = client.post(
            '/api/v1/ai/chat',
            headers=headers,
            json={'question': f'Question {index}', 'language': 'en'},
        )
        assert response.status_code in (502, 503)

    usage = client.get('/api/v1/usage', headers=headers)
    assert usage.status_code == 200
    assert usage.json()['used'] == 0


def test_guest_session_starts_with_21_responses():
    guest_client = TestClient(app)
    session = guest_client.get('/api/v1/guest/session')
    assert session.status_code == 200
    assert session.json()['free_limit'] == 21
    assert session.json()['remaining'] == 21


def test_guest_chat_does_not_persist_failed_response(monkeypatch):
    fail_ai_provider(monkeypatch)
    guest_client = TestClient(app)
    session = guest_client.get('/api/v1/guest/session')
    first = guest_client.post(
        '/api/v1/guest/chat',
        json={'question': 'Explain variables in programming', 'language': 'en'},
    )
    assert first.status_code in (502, 503)
    session_after = guest_client.get('/api/v1/guest/session')
    assert session_after.json()['remaining'] == 21


def test_guest_chat_continues_conversation_with_session_cookie(monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'DATABASE_PATH', tmp_path / 'guest-chat.db')
    monkeypatch.setattr(
        main.OpenAICompatibleProvider,
        'generate',
        lambda _provider, *_args: 'A helpful answer.',
    )

    with TestClient(app) as guest_client:
        first = guest_client.post(
            '/api/v1/guest/chat',
            json={'question': 'First question', 'language': 'en'},
        )
        assert first.status_code == 200
        conversation_id = first.json()['conversation_id']

        second = guest_client.post(
            '/api/v1/guest/chat',
            json={
                'question': 'Follow-up question',
                'language': 'en',
                'conversation_id': conversation_id,
            },
        )
        assert second.status_code == 200
        assert second.json()['conversation_id'] == conversation_id

        history = guest_client.get(f'/api/v1/guest/conversations/{conversation_id}')
        assert [message['content'] for message in history.json()['messages']] == [
            'First question',
            'A helpful answer.',
            'Follow-up question',
            'A helpful answer.',
        ]
        assert guest_client.get('/api/v1/guest/session').json()['remaining'] == 19


def test_ai_status_reports_real_configuration():
    response = client.get('/api/v1/ai/status')
    assert response.status_code == 200
    payload = response.json()
    assert payload['chat']['provider'] in ('openai', 'ollama', 'openai_compatible', 'custom')
    assert payload['chat']['model']
    assert payload['embeddings']['model']
    assert 'configured' in payload['chat']
    assert 'configured' in payload['embeddings']


def test_google_chat_bounds_response_and_allows_provider_latency(monkeypatch):
    monkeypatch.setenv('KAMPUS_AI_PROVIDER', 'google')
    monkeypatch.setenv('GOOGLE_API_KEY', 'test-key')
    request = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {'candidates': [{'content': {'parts': [{'text': 'A concise answer.'}]}}]}

    class FakeClient:
        def __init__(self, timeout):
            request['timeout'] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def post(self, _url, **kwargs):
            request.update(kwargs)
            return FakeResponse()

    monkeypatch.setattr(main.httpx, 'Client', FakeClient)
    answer = main.OpenAICompatibleProvider().generate('Question', 'en', 'Context')

    assert answer == 'A concise answer.'
    assert request['timeout'].read == 60
    assert request['json']['generationConfig']['maxOutputTokens'] == 512


def test_admin_media_upload_and_delete():
    login = client.post('/api/v1/auth/login', json={'email': 'admin@kampus.ai', 'password': 'password123'})
    assert login.status_code == 200
    token = login.json()['token']
    headers = {'Authorization': f'Bearer {token}'}

    response = client.post(
        '/api/v1/admin/media',
        headers=headers,
        data={'title': 'Test Campus Photo', 'university_id': '1'},
        files={'file': ('campus.png', b'\x89PNG\r\n\x1a\n', 'image/png')},
    )
    assert response.status_code == 200
    media_id = response.json()['id']

    listed = client.get('/api/v1/admin/media', headers=headers)
    assert listed.status_code == 200
    assert any(media['id'] == media_id for media in listed.json()['media'])

    deleted = client.delete(f'/api/v1/admin/media/{media_id}', headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()['deleted'] is True


def test_admin_can_grant_and_revoke_30_day_student_trial(monkeypatch, tmp_path):
    monkeypatch.setattr(main, 'DATABASE_PATH', tmp_path / 'trials.db')

    with TestClient(app) as trial_client:
        admin_login = trial_client.post(
            '/api/v1/auth/login',
            json={'email': 'admin@kampus.ai', 'password': 'password123'},
        )
        student_register = trial_client.post(
            '/api/v1/auth/register',
            json={
                'full_name': 'Trial Student',
                'email': 'trial.student@example.com',
                'password': 'test-password',
            },
        )
        assert admin_login.status_code == 200
        assert student_register.status_code == 200

        admin_headers = {'Authorization': f"Bearer {admin_login.json()['token']}"}
        student = student_register.json()['user']
        student_headers = {'Authorization': f"Bearer {student_register.json()['token']}"}

        forbidden = trial_client.get('/api/v1/admin/trials', headers=student_headers)
        assert forbidden.status_code == 403

        grant = trial_client.post(
            f"/api/v1/admin/trials/{student['id']}",
            headers=admin_headers,
        )
        assert grant.status_code == 200
        assert grant.json()['trial_days'] == 30
        assert grant.json()['expires_at']
        assert trial_client.post(
            f"/api/v1/admin/trials/{student['id']}",
            headers=admin_headers,
        ).status_code == 409

        usage = trial_client.get('/api/v1/usage', headers=student_headers).json()
        assert usage['subscription']['plan_code'] == 'trial'
        assert usage['remaining'] is None

        with main.get_db_connection() as connection:
            connection.execute(
                "UPDATE subscriptions SET expires_at = datetime(CURRENT_TIMESTAMP, '-1 day') WHERE user_id = ?",
                (student['id'],),
            )

        expired_usage = trial_client.get('/api/v1/usage', headers=student_headers).json()
        assert expired_usage['remaining'] == expired_usage['free_limit']
        listed = trial_client.get('/api/v1/admin/trials', headers=admin_headers).json()
        assert next(row for row in listed['students'] if row['id'] == student['id'])['trial_status'] == 'expired'

        regrant = trial_client.post(
            f"/api/v1/admin/trials/{student['id']}",
            headers=admin_headers,
        )
        assert regrant.status_code == 200

        revoke = trial_client.delete(
            f"/api/v1/admin/trials/{student['id']}",
            headers=admin_headers,
        )
        assert revoke.status_code == 200
        assert revoke.json()['status'] == 'removed'
        free_usage = trial_client.get('/api/v1/usage', headers=student_headers).json()
        assert free_usage['subscription']['plan_code'] == 'free'
        assert free_usage['remaining'] == free_usage['free_limit']


def test_admin_manages_users_courses_and_announcements():
    admin_login = client.post(
        '/api/v1/auth/login',
        json={'email': 'admin@kampus.ai', 'password': 'password123'},
    )
    assert admin_login.status_code == 200
    headers = {'Authorization': f"Bearer {admin_login.json()['token']}"}

    initial_summary = client.get('/api/v1/summary').json()
    assert initial_summary == {'students': 0, 'lecturers': 0, 'courses': 0, 'departments': 0}
    assert client.get('/api/v1/courses').json() == []
    assert client.get('/api/v1/announcements').json() == []

    created_user = client.post(
        '/api/v1/admin/users',
        headers=headers,
        json={
            'full_name': 'New Lecturer',
            'email': 'new.lecturer@example.com',
            'password': 'secure-password',
            'role': 'lecturer',
        },
    )
    assert created_user.status_code == 200
    managed_user_id = created_user.json()['user']['id']
    assert created_user.json()['user']['role'] == 'lecturer'
    assert client.put(
        f'/api/v1/admin/users/{managed_user_id}',
        headers=headers,
        json={'full_name': 'Updated Lecturer', 'email': 'updated.lecturer@example.com'},
    ).json()['user']['full_name'] == 'Updated Lecturer'
    assert client.patch(
        f'/api/v1/admin/users/{managed_user_id}/status',
        headers=headers,
        json={'status': 'inactive'},
    ).status_code == 200
    inactive_login = client.post(
        '/api/v1/auth/login',
        json={'email': 'updated.lecturer@example.com', 'password': 'secure-password'},
    )
    assert inactive_login.status_code == 401
    assert client.patch(
        f'/api/v1/admin/users/{managed_user_id}/status',
        headers=headers,
        json={'status': 'active'},
    ).status_code == 200
    assert client.get('/api/v1/admin/users', headers=headers).status_code == 200
    lecturer_login = client.post(
        '/api/v1/auth/login',
        json={'email': 'updated.lecturer@example.com', 'password': 'secure-password'},
    )
    lecturer_headers = {'Authorization': f"Bearer {lecturer_login.json()['token']}"}
    assert client.get('/api/v1/admin/users', headers=lecturer_headers).status_code == 403
    assert client.patch(
        f"/api/v1/admin/users/{admin_login.json()['user']['id']}/status",
        headers=headers,
        json={'status': 'inactive'},
    ).status_code == 409

    course = client.post(
        '/api/v1/admin/courses',
        headers=headers,
        json={'code': 'BIO101', 'title': 'Biology', 'lecturer': 'Updated Lecturer', 'credits': 3, 'students': 0},
    )
    assert course.status_code == 200
    course_id = course.json()['course']['id']
    assert client.get('/api/v1/courses').json()[0]['code'] == 'BIO101'
    assert client.put(
        f'/api/v1/admin/courses/{course_id}',
        headers=headers,
        json={'code': 'BIO102', 'title': 'Advanced Biology', 'lecturer': 'Updated Lecturer', 'credits': 4, 'students': 12},
    ).json()['course']['title'] == 'Advanced Biology'
    assert client.delete(f'/api/v1/admin/courses/{course_id}', headers=headers).json()['deleted'] is True

    announcement = client.post(
        '/api/v1/admin/announcements',
        headers=headers,
        json={'title': 'Welcome', 'body': 'Welcome to the course.', 'audience': 'student'},
    )
    assert announcement.status_code == 200
    announcement_id = announcement.json()['announcement']['id']
    assert client.get('/api/v1/announcements').json()[0]['title'] == 'Welcome'
    assert client.put(
        f'/api/v1/admin/announcements/{announcement_id}',
        headers=headers,
        json={'title': 'Updated welcome', 'body': 'Welcome to the new semester.', 'audience': 'all'},
    ).json()['announcement']['title'] == 'Updated welcome'
    assert client.delete(
        f'/api/v1/admin/announcements/{announcement_id}',
        headers=headers,
    ).json()['deleted'] is True
