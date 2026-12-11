import './style.css'
import { marked } from 'marked'

type Role = 'super_admin' | 'university_admin' | 'department_head' | 'lecturer' | 'student'

type UserSession = {
  id: number
  full_name: string
  email: string
  role: Role
  institution: string
  token: string
}

type DashboardData = {
  role: string
  title: string
  metrics: Record<string, string | number>
  cards: string[]
}

type DashboardReportData = {
  user: UserSession
  dashboard: DashboardData
  courses: CourseRow[]
  announcements: AnnouncementItem[]
}

type SummaryData = {
  students: number
  lecturers: number
  courses: number
  departments: number
}

type CourseRow = {
  id: number
  code: string
  title: string
  lecturer: string
  credits: number
  students: number
}

type AnnouncementItem = {
  id: number
  title: string
  body: string
  audience: string
}

type DashboardSection = 'dashboard' | 'courses' | 'students' | 'ai' | 'reports' | 'content' | 'trials' | 'manage'

type ChatConversation = {
  id: number
  title: string
  created_at: string
  updated_at: string
}

type ChatMessage = {
  id: number
  role: 'user' | 'assistant'
  content: string
  sources: string | null
  created_at: string
}

type PublicInfoPage = {
  eyebrow: string
  title: string
  description: string
  cards: { title: string; description: string }[]
  actionLabel: string
  actionHref: string
}

const defaultApiUrl = new URL(window.location.origin)
defaultApiUrl.port = '8000'
const BACKEND_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? defaultApiUrl.origin

const roleLabels: Record<Role, string> = {
  super_admin: 'Super Admin',
  university_admin: 'University Admin',
  department_head: 'Department Head',
  lecturer: 'Lecturer',
  student: 'Student',
}

function getCurrentUser(): UserSession | null {
  const raw = localStorage.getItem('kampus_ai_user')
  if (!raw) return null
  try {
    return JSON.parse(raw) as UserSession
  } catch {
    return null
  }
}

function setCurrentUser(user: UserSession | null) {
  if (!user) {
    localStorage.removeItem('kampus_ai_user')
    return
  }
  localStorage.setItem('kampus_ai_user', JSON.stringify(user))
}

function getHashRoute(): { page: string; section: DashboardSection | string } {
  const hash = window.location.hash.replace('#', '').trim()
  const [page, section] = hash.split('/')
  if (page === 'dashboard') {
    return { page, section: (section as DashboardSection) || 'dashboard' }
  }
  return { page: page || 'chat', section: section || 'dashboard' }
}

function getHashPage(): string {
  return getHashRoute().page
}

function formatRole(role: string) {
  return roleLabels[role as Role] ?? 'User'
}

function escapeHtml(value: string) {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;')
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const user = getCurrentUser()
  const headers = new Headers(init?.headers)
  headers.set('Content-Type', 'application/json')
  if (user?.token) headers.set('Authorization', `Bearer ${user.token}`)
  const response = await fetch(`${BACKEND_BASE}${path}`, {
    ...init,
    headers,
    credentials: init?.credentials ?? 'include',
  })

  if (!response.ok) {
    let detail = `Request failed: ${response.status}`
    try {
      const payload = await response.json() as { detail?: string }
      if (payload.detail) detail = payload.detail
    } catch {}
    throw new Error(detail)
  }

  return response.json() as Promise<T>
}

function renderPublicLayout(content: string) {
  const user = getCurrentUser()
  const navHtml = `
    <a href="#home">Home</a>
    <a href="#features">Features</a>
    <a href="#how-it-works">How it works</a>
    <a href="#pricing">Pricing</a>
    <a href="#faq">FAQ</a>
  `

  const topActions = user
    ? `<a class="primary-button" href="#dashboard">Open Dashboard</a>`
    : `<a class="ghost-link" href="#login">Log in</a><a class="primary-button" href="#register">Start Learning Free</a>`

  return `
    <div class="page-shell">
      <header class="topbar">
        <div class="brand-wrap">
          <div class="brand-mark">K</div>
          <div>
            <div class="brand-name">KAMPUS AI</div>
            <div class="brand-tag">Learn smarter. Achieve more.</div>
          </div>
        </div>

        <button class="mobile-menu-button" id="mobile-menu-button" type="button" aria-expanded="false" aria-controls="main-navigation">Menu</button>
        <nav class="main-nav" id="main-navigation" aria-label="Main navigation">
          ${navHtml}
        </nav>

        <div class="nav-actions">
          ${topActions}
        </div>
      </header>

      ${content}

      <footer class="site-footer">
        <div>
          <div class="brand-name">KAMPUS AI</div>
          <p>Learn smarter. Achieve more.</p>
        </div>
        <div class="footer-links">
          <a href="#about">About</a>
          <a href="#features">Features</a>
          <a href="#students">For Students</a>
          <a href="#lecturers">For Lecturers</a>
          <a href="#pricing">Pricing</a>
          <a href="#faq">FAQ</a>
          <a href="#contact">Help &amp; Support</a>
          <a href="#${user ? 'dashboard' : 'login'}">${user ? 'Dashboard' : 'Login'}</a>
        </div>
      </footer>
    </div>
  `
}

function renderLandingPage() {
  const html = `
    <main>
      <section class="hero" id="home">
        <div class="hero-copy">
          <span class="eyebrow">Student-first AI learning</span>
          <h1>Your University Journey, Powered by AI.</h1>
          <p>
            Understand difficult subjects, prepare for exams, summarize notes, and build a study plan with a personal AI tutor designed for university learning.
          </p>
          <div class="cta-row">
            <a class="primary-button" href="#register">Start Learning Free</a>
            <a class="secondary-button" href="#features">Explore Features</a>
          </div>
        </div>

        <div class="hero-panel ai-preview" aria-label="AI tutor preview">
          <div class="panel-header">
            <div class="preview-brand"><span class="status-dot"></span>KAMPUS AI Tutor</div>
            <span class="preview-language">English</span>
          </div>
          <div class="preview-chat">
            <div class="chat-message user">Explain photosynthesis in simple terms.</div>
            <div class="chat-message assistant">
              <strong>Photosynthesis</strong>
              <p>Plants use sunlight, water, and carbon dioxide to produce glucose and release oxygen.</p>
              <span class="source-chip">General explanation</span>
            </div>
            <div class="chat-message user">Give me a practice question.</div>
            <div class="chat-message assistant short">Why is chlorophyll important in this process?</div>
          </div>
          <a class="preview-input" href="#chat">Ask the AI tutor <span>↑</span></a>
        </div>
      </section>

      <section class="content-section" id="features">
        <div class="section-heading">
          <span class="eyebrow">AI learning tools</span>
          <h2>Everything you need to learn with confidence.</h2>
        </div>
        <div class="feature-grid">
          <article class="feature-card">
            <div class="icon-circle">01</div>
            <h3>AI Personal Tutor</h3>
            <p>Get clear explanations adapted to your academic level and subject.</p>
          </article>
          <article class="feature-card">
            <div class="icon-circle">02</div>
            <h3>Exam Assistant</h3>
            <p>Create practice questions and understand answers, not just memorize them.</p>
          </article>
          <article class="feature-card">
            <div class="icon-circle">03</div>
            <h3>Study Assistant</h3>
            <p>Turn long notes into summaries, flashcards, revision plans, and key points.</p>
          </article>
          <article class="feature-card">
            <div class="icon-circle">04</div>
            <h3>Document AI</h3>
            <p>Ask questions from authorized course documents and review source references.</p>
          </article>
          <article class="feature-card">
            <div class="icon-circle">05</div>
            <h3>Study Plans</h3>
            <p>Organize revision sessions around exams, assignments, and available time.</p>
          </article>
        </div>
      </section>

      <section class="content-section" id="how-it-works">
        <div class="section-heading">
          <span class="eyebrow">How it works</span>
          <h2>Start learning in three simple steps.</h2>
        </div>
        <div class="steps-grid">
          <article><span>01</span><h3>Create your profile</h3><p>Select your university, department, study year, and preferred language.</p></article>
          <article><span>02</span><h3>Choose a learning goal</h3><p>Ask for an explanation, upload study content, or generate practice questions.</p></article>
          <article><span>03</span><h3>Learn and improve</h3><p>Review answers, track your conversations, and build your next study plan.</p></article>
        </div>
      </section>

      <section class="content-section chat-product-section" id="ai">
        <div class="chat-product-copy">
          <span class="eyebrow">AI chat workspace</span>
          <h2>A tutor that meets you where you are.</h2>
          <p>Switch between explanations, summaries, quizzes, and study planning in one focused conversation.</p>
          <a class="primary-button" href="#chat">Open AI Tutor</a>
        </div>
        <div class="chat-product-preview">
          <div class="preview-toolbar"><span>AI Study Tutor</span><span class="status-dot"></span></div>
          <div class="preview-message">Can you explain the difference between correlation and causation?</div>
          <div class="preview-answer">Correlation shows a relationship between variables. Causation means one variable directly affects another. The distinction matters when interpreting research findings.</div>
          <div class="preview-actions"><span>Explain with an example</span><span>Create a quiz</span></div>
        </div>
      </section>

      <section class="content-section benefits-section">
        <div class="section-heading">
          <span class="eyebrow">Student benefits</span>
          <h2>Build understanding, not just answers.</h2>
        </div>
        <div class="benefits-grid">
          <article><h3>Learn at your pace</h3><p>Ask for simpler or deeper explanations until the concept makes sense.</p></article>
          <article><h3>Stay exam-ready</h3><p>Create practice questions and revision plans around your courses.</p></article>
          <article><h3>Use official content</h3><p>Authorized documents can provide sources and course-specific context.</p></article>
        </div>
      </section>

      <section class="content-section pricing-section" id="pricing">
        <div class="section-heading">
          <span class="eyebrow">Simple pricing</span>
          <h2>Start free, upgrade when you need more.</h2>
        </div>
        <div class="pricing-grid">
          <article class="price-card">
            <span class="plan-name">Free</span>
            <h3>21 AI responses</h3>
            <p>For trying the tutor and starting a study workflow.</p>
            <a class="secondary-button" href="#register">Start Free</a>
          </article>
          <article class="price-card featured">
            <span class="plan-name">Premium</span>
            <h3>Flexible plans</h3>
            <p>Monthly, semester, and yearly subscription options.</p>
            <a class="primary-button" href="#dashboard">View Plans</a>
          </article>
        </div>
      </section>

      <section class="content-section faq" id="faq">
        <div class="section-heading narrow">
          <span class="eyebrow">FAQs</span>
          <h2>Common questions.</h2>
        </div>
        <div class="faq-list">
          <div class="faq-item">
            <h3>What can I use KAMPUS AI for?</h3>
            <p>You can ask for explanations, summaries, practice questions, revision plans, and document-based help.</p>
          </div>
          <div class="faq-item">
            <h3>Does it support multiple languages?</h3>
            <p>Yes. The platform is designed for English and Amharic, with future language expansion in mind.</p>
          </div>
          <div class="faq-item">
            <h3>How does the free plan work?</h3>
            <p>Eligible students receive 21 successful AI responses. Failed requests do not consume quota.</p>
          </div>
        </div>
      </section>
    </main>
  `

  return renderPublicLayout(html)
}

function renderPublicInfoPage(page: PublicInfoPage) {
  return renderPublicLayout(`
    <main>
      <section class="content-section info-page">
        <div class="section-heading info-heading">
          <span class="eyebrow">${page.eyebrow}</span>
          <h2>${page.title}</h2>
          <p>${page.description}</p>
        </div>
        <div class="feature-grid">
          ${page.cards.map((card) => `
            <article class="feature-card">
              <h3>${card.title}</h3>
              <p>${card.description}</p>
            </article>
          `).join('')}
        </div>
        <div class="cta-row info-actions">
          <a class="primary-button" href="${page.actionHref}">${page.actionLabel}</a>
          <a class="secondary-button" href="#home">Back to Home</a>
        </div>
      </section>
    </main>
  `)
}

function renderChatPage() {
  return `
    <main class="chat-app">
      <aside class="chat-sidebar" id="chat-sidebar">
        <div class="chat-brand">
          <div class="brand-mark">K</div>
          <div><strong>KAMPUS AI</strong><span>AI study workspace</span></div>
          <button class="sidebar-close" id="sidebar-close" type="button" aria-label="Close sidebar">×</button>
        </div>
        <button class="new-chat-button" id="new-chat-button" type="button"><span>＋</span> New chat</button>
        <label class="conversation-search">
          <span>⌕</span>
          <input id="conversation-search" type="search" placeholder="Search conversations" />
        </label>
        <div class="conversation-list" id="conversation-list">
          <div class="chat-empty-state">Loading conversations...</div>
        </div>
        <div class="chat-profile">
          <div class="chat-avatar">G</div>
          <div class="chat-profile-copy"><strong>Guest</strong><span id="guest-quota">21 of 21 free answers</span></div>
          <a href="#login" class="chat-settings" aria-label="Log in or open settings">⚙</a>
        </div>
      </aside>

      <section class="chat-workspace">
        <header class="chat-mobile-header">
          <button id="sidebar-open" type="button" aria-label="Open sidebar">☰</button>
          <strong>KAMPUS AI</strong>
          <span id="mobile-quota">21 free</span>
        </header>
        <div class="chat-messages" id="chat-messages">
          <div class="chat-welcome">
            <div class="welcome-mark">K</div>
            <h1>What are you studying?</h1>
            <p>Ask a question, summarize a topic, or build a revision plan.</p>
            <div class="welcome-prompts">
              <button type="button" data-prompt="Explain this topic step by step">Explain a topic step by step</button>
              <button type="button" data-prompt="Create a practice quiz for my course">Create a practice quiz</button>
              <button type="button" data-prompt="Help me build a study plan for my exams">Build a study plan</button>
            </div>
          </div>
        </div>
        <form class="chat-composer" id="chat-composer">
          <div class="composer-row">
            <label class="attachment-button" title="Attach a personal text or PDF document">
              <input id="chat-file" type="file" accept=".pdf,.txt" />
              ＋
            </label>
            <textarea id="chat-input" rows="1" maxlength="2000" placeholder="Message KAMPUS AI..." aria-label="Message"></textarea>
            <button class="send-button" id="chat-send" type="submit" aria-label="Send message">↑</button>
          </div>
          <div class="composer-meta">
            <span id="chat-status">Guest chat · 21 free answers</span>
            <button id="stop-generating" type="button" hidden>Stop generating</button>
          </div>
        </form>
      </section>
    </main>
  `
}

function renderAuthPage(mode: 'login' | 'register') {
  const user = getCurrentUser()
  if (user) {
    window.location.hash = '#dashboard'
    return ''
  }

  const title = mode === 'login' ? 'Welcome back' : 'Create your account'
  const actionText = mode === 'login' ? 'Login' : 'Register'
  const secondaryText = mode === 'login' ? 'Need an account?' : 'Already have an account?'
  const altLink = mode === 'login' ? '#register' : '#login'
  const altLabel = mode === 'login' ? 'Register' : 'Login'

  return renderPublicLayout(`
    <main class="auth-shell">
      <section class="auth-card">
        <div class="auth-copy">
          <span class="eyebrow">Secure access</span>
          <h2>${title}</h2>
          <p>Access your personal study workspace and continue your university learning journey.</p>
          <ul>
            <li>AI tutoring and practice support</li>
            <li>Conversation history and study plans</li>
            <li>21 free successful AI responses</li>
          </ul>
        </div>

        <form class="auth-form" id="auth-form" data-mode="${mode}">
          ${mode === 'register' ? `<label><span>Full name</span><input name="full_name" type="text" placeholder="Enter your full name" required /></label>` : ''}
          <label><span>Email</span><input name="email" type="email" placeholder="name@kampus.ai" required /></label>
          <label><span>Password</span><input name="password" type="password" placeholder="Enter your password" required /></label>
          ${mode === 'register' ? `
            <label>
              <input name="role" type="hidden" value="student" />
            </label>
          ` : ''}
          <button class="primary-button auth-submit" type="submit">${actionText}</button>
          <p class="auth-switch">${secondaryText} <a href="${altLink}">${altLabel}</a></p>
        </form>
      </section>
    </main>
  `)
}

function buildSummaryCards(metrics: Record<string, string | number>) {
  return Object.entries(metrics)
    .map(([label, value]) => `
      <div class="metric-card">
        <span>${label.replace(/_/g, ' ')}</span>
        <strong>${value}</strong>
      </div>
    `)
    .join('')
}

function buildDashboardShell(user: UserSession, dashboard: DashboardData, courses: CourseRow[], announcements: AnnouncementItem[], activeSection: DashboardSection = 'dashboard') {
  const locationCards = dashboard.cards
    .map((card) => `<div class="list-card compact"><h3>${card}</h3><p>Operational overview for ${formatRole(user.role)}.</p></div>`)
    .join('')

  const sectionContent = (() => {
    switch (activeSection) {
      case 'courses':
        return `
          <div class="table-panel full-width">
            <div class="table-header">
              <h3>Course Catalog</h3>
              <span class="pill" id="course-result-count">${courses.length} ${courses.length === 1 ? 'course' : 'courses'}</span>
            </div>
            <label class="course-search">
              <span>Search courses</span>
              <input id="course-search-input" type="search" placeholder="Search by code, course, or lecturer" aria-label="Search courses by code, course title, or lecturer" />
            </label>
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Title</th>
                  <th>Lecturer</th>
                  <th>Credits</th>
                  <th>Students</th>
                </tr>
              </thead>
              <tbody id="course-catalog-body">
                ${renderCourseRows(courses)}
              </tbody>
            </table>
          </div>
        `
      case 'students':
        const studentCount = dashboard.metrics.total_students ?? dashboard.metrics.department_students ?? 0
        const lecturerCount = dashboard.metrics.lecturers ?? dashboard.metrics.total_lecturers ?? 0
        return `
          <div class="student-panel">
            <div class="stat-card"><span>Students</span><strong>${studentCount}</strong></div>
            <div class="stat-card"><span>Courses</span><strong>${courses.length}</strong></div>
            <div class="stat-card"><span>Lecturers</span><strong>${lecturerCount}</strong></div>
          </div>
          <div class="table-panel full-width">
            <div class="table-header">
              <h3>Course enrolment</h3>
              <span class="pill">${courses.length} courses</span>
            </div>
            <table>
              <thead>
                <tr><th>Code</th><th>Course</th><th>Lecturer</th><th>Students</th></tr>
              </thead>
              <tbody>
                ${courses.length ? courses.map((course) => `
                  <tr>
                    <td>${escapeHtml(course.code)}</td>
                    <td>${escapeHtml(course.title)}</td>
                    <td>${escapeHtml(course.lecturer)}</td>
                    <td>${course.students}</td>
                  </tr>
                `).join('') : '<tr><td colspan="4">No course data available.</td></tr>'}
              </tbody>
            </table>
          </div>
        `
      case 'ai':
        return `
          <div class="ai-panel">
            <div class="chat-box" aria-live="polite">
              <div class="chat-message assistant">Ask a study question to start a conversation with your AI tutor.</div>
            </div>
            <form class="ai-form" id="dashboard-ai-form">
              <input type="text" name="question" placeholder="Ask your AI tutor..." aria-label="Ask your AI tutor" required />
              <button class="primary-button" type="submit">Send</button>
            </form>
          </div>
        `
      case 'content':
        if (user.role === 'super_admin' || user.role === 'university_admin') {
          return `
            <div class="content-admin-grid">
              <div class="report-panel">
                <div class="table-header">
                  <h3>Upload PDF or text document</h3>
                  <span class="pill">Up to 10 MB</span>
                </div>
                <form class="admin-upload-form" id="document-upload-form">
                  <input type="text" name="title" placeholder="Document title" required />
                  <select name="university_id" id="document-university" required>
                    <option value="">Loading universities...</option>
                  </select>
                  <input type="file" name="file" accept=".pdf,.txt,application/pdf,text/plain" required />
                  <button class="primary-button" type="submit">Upload document</button>
                  <span class="upload-status" id="document-upload-status"></span>
                </form>
                <div id="admin-document-list" class="admin-content-list">Loading documents...</div>
              </div>
              <div class="report-panel">
                <div class="table-header">
                  <h3>Add campus photo</h3>
                  <span class="pill">Up to 5 MB</span>
                </div>
                <form class="admin-upload-form" id="media-upload-form">
                  <input type="text" name="title" placeholder="Photo title" required />
                  <select name="university_id" id="media-university" required>
                    <option value="">Loading universities...</option>
                  </select>
                  <input type="file" name="file" accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp" required />
                  <button class="primary-button" type="submit">Upload photo</button>
                  <span class="upload-status" id="media-upload-status"></span>
                </form>
                <div id="admin-media-list" class="admin-content-list">Loading photos...</div>
              </div>
            </div>
          `
        }
        return `
          <div class="report-panel">
            <div class="stat-card"><span>Learning materials</span><strong>Ask in AI Chat</strong></div>
            <div class="stat-card"><span>Course documents</span><strong>Available</strong></div>
          </div>
        `
      case 'trials':
        if (user.role === 'super_admin' || user.role === 'university_admin') {
          return `
            <div class="report-panel full-width">
              <div class="table-header">
                <h3>Student free trials</h3>
                <span class="pill">30 days</span>
              </div>
              <p class="trial-help">Grant students a 30-day AI premium trial or remove an active trial at any time.</p>
              <div id="admin-trial-list" class="admin-content-list">Loading student trials...</div>
            </div>
          `
        }
        return `
          <div class="report-panel">
            <div class="stat-card"><span>Free trials</span><strong>Admin access only</strong></div>
          </div>
        `
      case 'manage':
        if (user.role === 'super_admin' || user.role === 'university_admin') {
          return `
            <div class="admin-management-grid">
              <section class="report-panel admin-management-panel">
                <div class="table-header"><h3>People</h3><span class="pill">Students and staff</span></div>
                <form class="admin-upload-form" id="admin-user-form">
                  <input type="hidden" name="user_id" />
                  <input type="text" name="full_name" placeholder="Full name" minlength="2" maxlength="200" required />
                  <input type="email" name="email" placeholder="Email address" maxlength="200" required />
                  <input type="password" name="password" placeholder="Initial password (8+ characters)" minlength="8" />
                  <select name="role" required>
                    <option value="student">Student</option>
                    <option value="lecturer">Lecturer</option>
                    ${user.role === 'super_admin' ? `
                      <option value="department_head">Department head</option>
                      <option value="university_admin">University admin</option>
                      <option value="super_admin">Super admin</option>
                    ` : ''}
                  </select>
                  <button class="primary-button" type="submit">Add account</button>
                  <button class="secondary-button" id="admin-user-cancel" type="button" hidden>Cancel edit</button>
                  <span class="upload-status" id="admin-user-status" aria-live="polite"></span>
                </form>
                <div id="admin-user-list" class="admin-content-list">Loading accounts...</div>
              </section>
              <section class="report-panel admin-management-panel">
                <div class="table-header"><h3>Courses</h3><span class="pill">Catalog</span></div>
                <form class="admin-upload-form" id="admin-course-form">
                  <input type="hidden" name="course_id" />
                  <input type="text" name="code" placeholder="Course code" minlength="2" maxlength="20" required />
                  <input type="text" name="title" placeholder="Course title" minlength="2" maxlength="200" required />
                  <input type="text" name="lecturer" placeholder="Lecturer name" minlength="2" maxlength="200" required />
                  <input type="number" name="credits" placeholder="Credits" min="1" max="20" required />
                  <input type="number" name="students" placeholder="Student count (optional)" min="0" value="0" />
                  <button class="primary-button" type="submit">Add course</button>
                  <button class="secondary-button" id="admin-course-cancel" type="button" hidden>Cancel edit</button>
                  <span class="upload-status" id="admin-course-status" aria-live="polite"></span>
                </form>
                <div id="admin-course-list" class="admin-content-list">Loading courses...</div>
              </section>
              <section class="report-panel admin-management-panel">
                <div class="table-header"><h3>Announcements</h3><span class="pill">Messages</span></div>
                <form class="admin-upload-form" id="admin-announcement-form">
                  <input type="hidden" name="announcement_id" />
                  <input type="text" name="title" placeholder="Announcement title" minlength="2" maxlength="200" required />
                  <textarea name="body" placeholder="Announcement message" minlength="2" maxlength="5000" rows="4" required></textarea>
                  <select name="audience" required>
                    <option value="all">Everyone</option>
                    <option value="student">Students</option>
                    <option value="lecturer">Lecturers</option>
                  </select>
                  <button class="primary-button" type="submit">Publish announcement</button>
                  <button class="secondary-button" id="admin-announcement-cancel" type="button" hidden>Cancel edit</button>
                  <span class="upload-status" id="admin-announcement-status" aria-live="polite"></span>
                </form>
                <div id="admin-announcement-list" class="admin-content-list">Loading announcements...</div>
              </section>
            </div>
          `
        }
        return '<div class="report-panel">Admin access required.</div>'
      case 'reports':
        if (user.role === 'super_admin' || user.role === 'university_admin') {
          return `
            <div class="report-panel full-width">
              <div class="table-header">
                <h3>Payment approvals</h3>
                <span class="pill">Manual verification required</span>
              </div>
              <div id="payment-approval-list" class="student-panel">Loading payments...</div>
            </div>
          `
        }
        return `
          <div class="report-panel">
            <div class="stat-card"><span>Academic reports</span><strong>Available</strong></div>
            <div class="stat-card"><span>AI activity</span><strong>Tracked</strong></div>
            <div class="stat-card"><span>Payment status</span><strong>Verified by admin</strong></div>
          </div>
        `
      default:
        return `
          <div class="panel-grid">
            <div class="table-panel">
              <div class="table-header">
                <h3>Course Overview</h3>
                <span class="pill">${courses.length} courses</span>
              </div>
              <table>
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Course</th>
                    <th>Lecturer</th>
                    <th>Students</th>
                  </tr>
                </thead>
                <tbody>
                    ${courses.length ? courses.map((course) => `
                    <tr>
                        <td>${escapeHtml(course.code)}</td>
                        <td>${escapeHtml(course.title)}</td>
                        <td>${escapeHtml(course.lecturer)}</td>
                      <td>${course.students}</td>
                    </tr>
                    `).join('') : '<tr><td colspan="4">No courses have been added.</td></tr>'}
                </tbody>
              </table>
            </div>

            <div class="announcement-panel">
              <div class="table-header">
                <h3>Announcements</h3>
                <span class="pill">${announcements.length}</span>
              </div>
              ${announcements.length ? announcements.slice(0, 3).map((item) => `
                <div class="announcement-item">
                  <strong>${escapeHtml(item.title)}</strong>
                  <p>${escapeHtml(item.body)}</p>
                </div>
              `).join('') : '<p class="empty-admin-state">No announcements yet.</p>'}
            </div>
          </div>
        `
    }
  })()

  const profile = `
    <div class="profile-card">
      <div class="avatar">${escapeHtml(user.full_name.split(' ').map((part) => part[0]).slice(0, 2).join('').toUpperCase())}</div>
      <div>
        <h3>${escapeHtml(user.full_name)}</h3>
        <p>${formatRole(user.role)}</p>
        <span>${escapeHtml(user.institution)}</span>
      </div>
    </div>
  `

  return `
    <main class="dashboard-shell">
      <aside class="sidebar">
        <div class="brand-wrap side-brand">
          <div class="brand-mark">K</div>
          <div>
            <div class="brand-name">KAMPUS AI</div>
            <div class="brand-tag">${formatRole(user.role)}</div>
          </div>
        </div>

        <nav class="sidebar-nav">
          <a href="#dashboard" class="${activeSection === 'dashboard' ? 'active' : ''}">Dashboard</a>
          <a href="#dashboard/courses" class="${activeSection === 'courses' ? 'active' : ''}">Courses</a>
          <a href="#dashboard/students" class="${activeSection === 'students' ? 'active' : ''}">Students</a>
          <a href="#dashboard/ai" class="${activeSection === 'ai' ? 'active' : ''}">AI Tools</a>
          ${user.role === 'super_admin' || user.role === 'university_admin'
            ? `<a href="#dashboard/content" class="${activeSection === 'content' ? 'active' : ''}">Content</a>`
            : ''}
          ${user.role === 'super_admin' || user.role === 'university_admin'
            ? `<a href="#dashboard/trials" class="${activeSection === 'trials' ? 'active' : ''}">Trials</a>`
            : ''}
          ${user.role === 'super_admin' || user.role === 'university_admin'
            ? `<a href="#dashboard/manage" class="${activeSection === 'manage' ? 'active' : ''}">Manage</a>`
            : ''}
          <a href="#dashboard/reports" class="${activeSection === 'reports' ? 'active' : ''}">Reports</a>
        </nav>

        <button class="primary-button sidebar-logout" id="logout-button" type="button">Logout</button>
      </aside>

      <section class="dashboard-main">
        <header class="dashboard-header">
          <div>
            <span class="eyebrow">${dashboard.title}</span>
            <h2>Welcome, ${escapeHtml(user.full_name)}</h2>
          </div>
          <button class="secondary-button" id="generate-report-button" type="button">Generate Report</button>
        </header>

        <div class="metric-grid">
          ${buildSummaryCards(dashboard.metrics)}
        </div>

        <div class="dashboard-grid">
          <div class="dashboard-section wide">${profile}<div class="mini-list">${locationCards}</div></div>
          <div class="dashboard-section">
            <h3>Today’s Activity</h3>
            <ul class="activity-list">
              <li>${courses.length} courses available in the catalog</li>
              <li>${announcements.length} current ${announcements.length === 1 ? 'announcement' : 'announcements'}</li>
              <li>AI learning tools available</li>
            </ul>
          </div>
        </div>

        ${sectionContent}
      </section>
    </main>
  `
}

async function renderDashboardPage(section: string = 'dashboard') {
  const user = getCurrentUser()
  if (!user) {
    window.location.hash = '#login'
    return
  }

  const activeSection = (section as DashboardSection) || 'dashboard'

  try {
    const [dashboard, summary, courses, announcements] = await Promise.all([
      fetchJson<DashboardData>(`/api/v1/dashboard/${user.role}`),
      fetchJson<SummaryData>('/api/v1/summary'),
      fetchJson<CourseRow[]>('/api/v1/courses'),
      fetchJson<AnnouncementItem[]>('/api/v1/announcements'),
    ])

    const metrics = {
      ...dashboard.metrics,
      total_students: summary.students,
      lecturers: summary.lecturers,
      courses: summary.courses,
      departments: summary.departments,
    }

    const app = document.querySelector<HTMLDivElement>('#app')!
    const reportData: DashboardReportData = {
      user,
      dashboard: { ...dashboard, metrics },
      courses,
      announcements,
    }
    app.innerHTML = buildDashboardShell(
      user,
      reportData.dashboard,
      courses,
      announcements,
      activeSection,
    )
    bindDashboardActions(reportData)
  } catch (error) {
    const app = document.querySelector<HTMLDivElement>('#app')!
    const message = error instanceof Error ? error.message : 'Dashboard could not be loaded.'
    app.innerHTML = `<main class="dashboard-error" role="alert"><h2>Unable to load dashboard</h2><p>${escapeHtml(message)}</p><button class="primary-button" id="retry-dashboard" type="button">Retry</button></main>`
    document.getElementById('retry-dashboard')?.addEventListener('click', () => window.location.reload())
  }
}

function csvCell(value: string | number) {
  return `"${String(value).replaceAll('"', '""')}"`
}

function renderCourseRows(courses: CourseRow[]) {
  if (!courses.length) return '<tr><td colspan="5">No courses match your search.</td></tr>'
  return courses.map((course) => `
    <tr>
      <td>${escapeHtml(course.code)}</td>
      <td>${escapeHtml(course.title)}</td>
      <td>${escapeHtml(course.lecturer)}</td>
      <td>${course.credits}</td>
      <td>${course.students}</td>
    </tr>
  `).join('')
}

function downloadDashboardReport(report: DashboardReportData) {
  const rows: (string | number)[][] = [
    ['KAMPUS AI Dashboard Report'],
    ['Generated at', new Date().toISOString()],
    ['Account', report.user.full_name],
    ['Role', formatRole(report.user.role)],
    ['Institution', report.user.institution],
    [],
    ['Metric', 'Value'],
    ...Object.entries(report.dashboard.metrics),
    [],
    ['Courses'],
    ['Code', 'Title', 'Lecturer', 'Credits', 'Students'],
    ...report.courses.map((course) => [course.code, course.title, course.lecturer, course.credits, course.students]),
    [],
    ['Announcements'],
    ['Title', 'Audience', 'Message'],
    ...report.announcements.map((announcement) => [announcement.title, announcement.audience, announcement.body]),
  ]
  const csv = rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `kampus-ai-dashboard-${new Date().toISOString().slice(0, 10)}.csv`
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function bindAdminManagementActions() {
  const userForm = document.getElementById('admin-user-form') as HTMLFormElement | null
  const userList = document.getElementById('admin-user-list')
  const userStatus = document.getElementById('admin-user-status')
  const userCancel = document.getElementById('admin-user-cancel') as HTMLButtonElement | null
  const courseForm = document.getElementById('admin-course-form') as HTMLFormElement | null
  const courseList = document.getElementById('admin-course-list')
  const courseStatus = document.getElementById('admin-course-status')
  const courseCancel = document.getElementById('admin-course-cancel') as HTMLButtonElement | null
  const announcementForm = document.getElementById('admin-announcement-form') as HTMLFormElement | null
  const announcementList = document.getElementById('admin-announcement-list')
  const announcementStatus = document.getElementById('admin-announcement-status')
  const announcementCancel = document.getElementById('admin-announcement-cancel') as HTMLButtonElement | null

  if (!userForm || !userList || !courseForm || !courseList || !announcementForm || !announcementList) return

  type AdminUser = {
    id: number
    full_name: string
    email: string
    role: Role
    status: 'active' | 'inactive'
  }

  const loadUsers = async () => {
    try {
      const data = await fetchJson<{ users: AdminUser[] }>('/api/v1/admin/users')
      userList.innerHTML = data.users.length
        ? data.users.map((managedUser) => `
          <div class="admin-content-row">
            <div>
              <strong>${escapeHtml(managedUser.full_name)}</strong>
              <span>${escapeHtml(managedUser.email)} · ${escapeHtml(formatRole(managedUser.role))} · ${managedUser.status}</span>
            </div>
            <button type="button" class="secondary-button managed-user-edit" data-user-id="${managedUser.id}">Edit</button>
            <button type="button" class="secondary-button managed-user-toggle" data-user-id="${managedUser.id}" data-next-status="${managedUser.status === 'active' ? 'inactive' : 'active'}">${managedUser.status === 'active' ? 'Deactivate' : 'Reactivate'}</button>
          </div>
        `).join('')
        : '<div class="chat-empty-state">No accounts have been added.</div>'

      userList.querySelectorAll<HTMLButtonElement>('.managed-user-edit').forEach((button) => {
        button.addEventListener('click', () => {
          const managedUser = data.users.find((item) => item.id === Number(button.dataset.userId))
          if (!managedUser) return
          userForm.dataset.editId = String(managedUser.id)
          ;(userForm.elements.namedItem('full_name') as HTMLInputElement).value = managedUser.full_name
          ;(userForm.elements.namedItem('email') as HTMLInputElement).value = managedUser.email
          ;(userForm.elements.namedItem('password') as HTMLInputElement).disabled = true
          ;(userForm.elements.namedItem('role') as HTMLSelectElement).disabled = true
          userForm.querySelector<HTMLButtonElement>('button[type="submit"]')!.textContent = 'Save account'
          userCancel!.hidden = false
          userForm.scrollIntoView({ behavior: 'smooth', block: 'center' })
        })
      })

      userList.querySelectorAll<HTMLButtonElement>('.managed-user-toggle').forEach((button) => {
        button.addEventListener('click', async () => {
          const id = button.dataset.userId
          if (!id) return
          button.disabled = true
          try {
            await fetchJson(`/api/v1/admin/users/${id}/status`, {
              method: 'PATCH',
              body: JSON.stringify({ status: button.dataset.nextStatus }),
            })
            window.location.reload()
          } catch (error) {
            button.disabled = false
            button.textContent = error instanceof Error ? error.message : 'Account update failed'
          }
        })
      })
    } catch (error) {
      userList.textContent = error instanceof Error ? error.message : 'Unable to load accounts.'
    }
  }

  const loadCourses = async () => {
    try {
      const data = await fetchJson<{ courses: CourseRow[] }>('/api/v1/admin/courses')
      courseList.innerHTML = data.courses.length
        ? data.courses.map((course) => `
          <div class="admin-content-row">
            <div>
              <strong>${escapeHtml(course.code)} · ${escapeHtml(course.title)}</strong>
              <span>${escapeHtml(course.lecturer)} · ${course.credits} credits · ${course.students} students</span>
            </div>
            <button type="button" class="secondary-button managed-course-edit" data-course-id="${course.id}">Edit</button>
            <button type="button" class="secondary-button managed-course-delete" data-course-id="${course.id}">Delete</button>
          </div>
        `).join('')
        : '<div class="chat-empty-state">No courses have been added.</div>'

      courseList.querySelectorAll<HTMLButtonElement>('.managed-course-edit').forEach((button) => {
        button.addEventListener('click', () => {
          const course = data.courses.find((item) => item.id === Number(button.dataset.courseId))
          if (!course) return
          courseForm.dataset.editId = String(course.id)
          ;(courseForm.elements.namedItem('code') as HTMLInputElement).value = course.code
          ;(courseForm.elements.namedItem('title') as HTMLInputElement).value = course.title
          ;(courseForm.elements.namedItem('lecturer') as HTMLInputElement).value = course.lecturer
          ;(courseForm.elements.namedItem('credits') as HTMLInputElement).value = String(course.credits)
          ;(courseForm.elements.namedItem('students') as HTMLInputElement).value = String(course.students)
          courseForm.querySelector<HTMLButtonElement>('button[type="submit"]')!.textContent = 'Save course'
          courseCancel!.hidden = false
          courseForm.scrollIntoView({ behavior: 'smooth', block: 'center' })
        })
      })

      courseList.querySelectorAll<HTMLButtonElement>('.managed-course-delete').forEach((button) => {
        button.addEventListener('click', async () => {
          const id = button.dataset.courseId
          if (!id || !window.confirm('Delete this course?')) return
          button.disabled = true
          try {
            await fetchJson(`/api/v1/admin/courses/${id}`, { method: 'DELETE' })
            window.location.reload()
          } catch (error) {
            button.disabled = false
            button.textContent = error instanceof Error ? error.message : 'Course deletion failed'
          }
        })
      })
    } catch (error) {
      courseList.textContent = error instanceof Error ? error.message : 'Unable to load courses.'
    }
  }

  const loadAnnouncements = async () => {
    try {
      const data = await fetchJson<{ announcements: AnnouncementItem[] }>('/api/v1/announcements')
      announcementList.innerHTML = data.announcements.length
        ? data.announcements.map((announcement) => `
          <div class="admin-content-row">
            <div>
              <strong>${escapeHtml(announcement.title)}</strong>
              <span>${escapeHtml(announcement.audience)} · ${escapeHtml(announcement.body)}</span>
            </div>
            <button type="button" class="secondary-button managed-announcement-edit" data-announcement-id="${announcement.id}">Edit</button>
            <button type="button" class="secondary-button managed-announcement-delete" data-announcement-id="${announcement.id}">Delete</button>
          </div>
        `).join('')
        : '<div class="chat-empty-state">No announcements have been published.</div>'

      announcementList.querySelectorAll<HTMLButtonElement>('.managed-announcement-edit').forEach((button) => {
        button.addEventListener('click', () => {
          const announcement = data.announcements.find((item) => item.id === Number(button.dataset.announcementId))
          if (!announcement) return
          announcementForm.dataset.editId = String(announcement.id)
          ;(announcementForm.elements.namedItem('title') as HTMLInputElement).value = announcement.title
          ;(announcementForm.elements.namedItem('body') as HTMLTextAreaElement).value = announcement.body
          ;(announcementForm.elements.namedItem('audience') as HTMLSelectElement).value = announcement.audience
          announcementForm.querySelector<HTMLButtonElement>('button[type="submit"]')!.textContent = 'Save announcement'
          announcementCancel!.hidden = false
          announcementForm.scrollIntoView({ behavior: 'smooth', block: 'center' })
        })
      })

      announcementList.querySelectorAll<HTMLButtonElement>('.managed-announcement-delete').forEach((button) => {
        button.addEventListener('click', async () => {
          const id = button.dataset.announcementId
          if (!id || !window.confirm('Delete this announcement?')) return
          button.disabled = true
          try {
            await fetchJson(`/api/v1/admin/announcements/${id}`, { method: 'DELETE' })
            window.location.reload()
          } catch (error) {
            button.disabled = false
            button.textContent = error instanceof Error ? error.message : 'Announcement deletion failed'
          }
        })
      })
    } catch (error) {
      announcementList.textContent = error instanceof Error ? error.message : 'Unable to load announcements.'
    }
  }

  const resetForm = (form: HTMLFormElement, status: HTMLElement | null, cancel: HTMLButtonElement | null) => {
    form.reset()
    delete form.dataset.editId
    const password = form.elements.namedItem('password')
    if (password instanceof HTMLInputElement) password.disabled = false
    const role = form.elements.namedItem('role')
    if (role instanceof HTMLSelectElement) role.disabled = false
    form.querySelector<HTMLButtonElement>('button[type="submit"]')!.textContent =
      form === userForm ? 'Add account' : form === courseForm ? 'Add course' : 'Publish announcement'
    if (cancel) cancel.hidden = true
    if (status) status.textContent = ''
  }

  const bindForm = (
    form: HTMLFormElement,
    status: HTMLElement | null,
    cancel: HTMLButtonElement | null,
    endpoint: string,
    resourceKey: string,
  ) => {
    form.addEventListener('submit', async (event) => {
      event.preventDefault()
      const submit = form.querySelector<HTMLButtonElement>('button[type="submit"]')!
      const formValues = new FormData(form)
      const editId = form.dataset.editId
      let payload: Record<string, string | number>
      if (resourceKey === 'user') {
        payload = {
          full_name: String(formValues.get('full_name') ?? ''),
          email: String(formValues.get('email') ?? ''),
        }
        if (!editId) {
          payload.password = String(formValues.get('password') ?? '')
          payload.role = String(formValues.get('role') ?? 'student')
        }
      } else if (resourceKey === 'course') {
        payload = {
          code: String(formValues.get('code') ?? ''),
          title: String(formValues.get('title') ?? ''),
          lecturer: String(formValues.get('lecturer') ?? ''),
          credits: Number(formValues.get('credits')),
          students: Number(formValues.get('students') || 0),
        }
      } else {
        payload = {
          title: String(formValues.get('title') ?? ''),
          body: String(formValues.get('body') ?? ''),
          audience: String(formValues.get('audience') ?? 'all'),
        }
      }

      submit.disabled = true
      if (status) status.textContent = editId ? 'Saving changes...' : 'Saving...'
      try {
        const method = editId ? 'PUT' : 'POST'
        const path = editId ? `${endpoint}/${editId}` : endpoint
        await fetchJson(path, { method, body: JSON.stringify(payload) })
        window.location.reload()
      } catch (error) {
        if (status) status.textContent = error instanceof Error ? error.message : 'Unable to save changes.'
      } finally {
        submit.disabled = false
      }
    })

    cancel?.addEventListener('click', () => resetForm(form, status, cancel))
  }

  bindForm(userForm, userStatus, userCancel, '/api/v1/admin/users', 'user')
  bindForm(courseForm, courseStatus, courseCancel, '/api/v1/admin/courses', 'course')
  bindForm(announcementForm, announcementStatus, announcementCancel, '/api/v1/admin/announcements', 'announcement')
  void loadUsers()
  void loadCourses()
  void loadAnnouncements()
}

function bindDashboardActions(reportData: DashboardReportData) {
  if (document.getElementById('admin-user-form')) bindAdminManagementActions()

  document.getElementById('logout-button')?.addEventListener('click', () => {
    setCurrentUser(null)
    window.location.hash = '#home'
  })

  document.getElementById('generate-report-button')?.addEventListener('click', () => {
    downloadDashboardReport(reportData)
  })

  const courseSearch = document.getElementById('course-search-input') as HTMLInputElement | null
  const courseTableBody = document.getElementById('course-catalog-body')
  const courseCount = document.getElementById('course-result-count')
  courseSearch?.addEventListener('input', () => {
    const query = courseSearch.value.trim().toLocaleLowerCase()
    const filteredCourses = reportData.courses.filter((course) =>
      [course.code, course.title, course.lecturer].some((value) =>
        value.toLocaleLowerCase().includes(query)
      )
    )
    if (courseTableBody) courseTableBody.innerHTML = renderCourseRows(filteredCourses)
    if (courseCount) {
      courseCount.textContent = `${filteredCourses.length} ${filteredCourses.length === 1 ? 'course' : 'courses'}`
    }
  })

  const paymentList = document.getElementById('payment-approval-list')
  if (paymentList) {
    void (async () => {
      try {
        type Payment = {
          id: number
          full_name: string
          email: string
          provider: string
          transaction_reference: string
          amount: number
          status: string
          plan_code: string
        }
        const data = await fetchJson<{ payments: Payment[] }>('/api/v1/payments')
        if (data.payments.length === 0) {
          paymentList.textContent = 'No submitted payments.'
          return
        }
        paymentList.innerHTML = data.payments.map((payment) => `
          <div class="stat-card payment-row">
            <strong>${payment.full_name}</strong>
            <span>${payment.email}</span>
            <span>${payment.provider} | ${payment.transaction_reference}</span>
            <span>${payment.amount} ETB | ${payment.plan_code} | ${payment.status}</span>
            ${payment.status === 'pending' ? `
              <button class="primary-button payment-action" data-payment-action="verify" data-payment-id="${payment.id}">Approve</button>
              <button class="secondary-button payment-action" data-payment-action="reject" data-payment-id="${payment.id}">Reject</button>
            ` : ''}
          </div>
        `).join('')

        paymentList.querySelectorAll<HTMLButtonElement>('.payment-action').forEach((button) => {
          button.addEventListener('click', async () => {
            const action = button.dataset.paymentAction
            const paymentId = button.dataset.paymentId
            try {
              await fetchJson(`/api/v1/payments/${paymentId}/${action}`, { method: 'POST' })
              window.location.reload()
            } catch (error) {
              button.textContent = error instanceof Error ? error.message : 'Action failed'
            }
          })
        })
      } catch (error) {
        paymentList.textContent = error instanceof Error ? error.message : 'Unable to load payments.'
      }
    })()
  }

  const documentList = document.getElementById('admin-document-list')
  const mediaList = document.getElementById('admin-media-list')
  const trialList = document.getElementById('admin-trial-list')

  const loadTrials = async () => {
    if (!trialList) return
    try {
      type TrialStudent = {
        id: number
        full_name: string
        email: string
        trial_status: 'active' | 'expired' | 'none'
        expires_at: string | null
      }
      const data = await fetchJson<{ students: TrialStudent[]; trial_days: number }>('/api/v1/admin/trials')
      trialList.innerHTML = data.students.length
        ? data.students.map((student) => {
          const hasTrial = student.trial_status === 'active' || student.trial_status === 'expired'
          const status = student.trial_status === 'active'
            ? `Active until ${escapeHtml(student.expires_at ?? '')}`
            : student.trial_status === 'expired'
              ? 'Expired'
              : 'No trial'
          return `
            <div class="admin-content-row trial-admin-row">
              <div><strong>${escapeHtml(student.full_name)}</strong><span>${escapeHtml(student.email)}</span></div>
              <span class="trial-status">${status}</span>
              <div class="trial-actions">
                ${student.trial_status !== 'active'
                  ? `<button type="button" class="primary-button trial-action" data-trial-action="grant" data-student-id="${student.id}">Grant ${data.trial_days}-day trial</button>`
                  : ''}
                ${hasTrial
                  ? `<button type="button" class="secondary-button trial-action" data-trial-action="remove" data-student-id="${student.id}">Remove</button>`
                  : ''}
              </div>
            </div>
          `
        }).join('')
        : '<div class="chat-empty-state">No student accounts found.</div>'

      trialList.querySelectorAll<HTMLButtonElement>('.trial-action').forEach((button) => {
        button.addEventListener('click', async () => {
          const studentId = button.dataset.studentId
          const isGrant = button.dataset.trialAction === 'grant'
          if (!studentId) return
          button.disabled = true
          try {
            await fetchJson(
              `/api/v1/admin/trials/${studentId}`,
              { method: isGrant ? 'POST' : 'DELETE' },
            )
            await loadTrials()
          } catch (error) {
            button.disabled = false
            button.textContent = error instanceof Error ? error.message : 'Trial update failed'
          }
        })
      })
    } catch (error) {
      trialList.textContent = error instanceof Error ? error.message : 'Unable to load student trials.'
    }
  }

  if (trialList) void loadTrials()

  const loadUniversities = async () => {
    const data = await fetchJson<{ universities: Array<{ id: number; name: string }> }>('/api/v1/universities')
    document.querySelectorAll<HTMLSelectElement>('#document-university, #media-university').forEach((select) => {
      select.innerHTML = data.universities.map((university) =>
        `<option value="${university.id}">${escapeHtml(university.name)}</option>`
      ).join('')
    })
  }

  const loadDocuments = async () => {
    if (!documentList) return
    try {
      type AdminDocument = {
        id: number
        title: string
        filename: string
        status: string
        size_bytes: number
        error_message: string | null
      }
      const data = await fetchJson<{ documents: AdminDocument[] }>('/api/v1/admin/documents')
      documentList.innerHTML = data.documents.length
        ? data.documents.map((document) => `
          <div class="admin-content-row">
            <div><strong>${escapeHtml(document.title)}</strong><span>${escapeHtml(document.filename)} · ${document.status}</span></div>
            ${document.status !== 'ready' ? `<button type="button" class="secondary-button document-index" data-document-id="${document.id}">Index</button>` : ''}
            <button type="button" class="secondary-button document-delete" data-document-id="${document.id}">Delete</button>
          </div>
        `).join('')
        : '<div class="chat-empty-state">No documents uploaded</div>'

      documentList.querySelectorAll<HTMLButtonElement>('.document-index').forEach((button) => {
        button.addEventListener('click', async () => {
          button.disabled = true
          button.textContent = 'Indexing...'
          try {
            await fetchJson(`/api/v1/admin/documents/${button.dataset.documentId}/index`, { method: 'POST', body: null })
            await loadDocuments()
          } catch (error) {
            button.disabled = false
            button.textContent = error instanceof Error ? error.message : 'Index failed'
          }
        })
      })
      documentList.querySelectorAll<HTMLButtonElement>('.document-delete').forEach((button) => {
        button.addEventListener('click', async () => {
          await fetchJson(`/api/v1/admin/documents/${button.dataset.documentId}`, { method: 'DELETE', body: null })
          await loadDocuments()
        })
      })
    } catch (error) {
      documentList.textContent = error instanceof Error ? error.message : 'Unable to load documents.'
    }
  }

  const loadMedia = async () => {
    if (!mediaList) return
    try {
      type AdminMedia = { id: number; title: string; filename: string }
      const data = await fetchJson<{ media: AdminMedia[] }>('/api/v1/admin/media')
      mediaList.innerHTML = data.media.length
        ? data.media.map((photo) => `
          <div class="admin-content-row">
            <div><strong>${escapeHtml(photo.title)}</strong><span>${escapeHtml(photo.filename)}</span></div>
            <img class="admin-photo-preview" src="${BACKEND_BASE}/api/v1/media/photos/${photo.id}" alt="${escapeHtml(photo.title)}" />
            <button type="button" class="secondary-button media-delete" data-media-id="${photo.id}">Delete</button>
          </div>
        `).join('')
        : '<div class="chat-empty-state">No photos uploaded</div>'
      mediaList.querySelectorAll<HTMLButtonElement>('.media-delete').forEach((button) => {
        button.addEventListener('click', async () => {
          await fetchJson(`/api/v1/admin/media/${button.dataset.mediaId}`, { method: 'DELETE', body: null })
          await loadMedia()
        })
      })
    } catch (error) {
      mediaList.textContent = error instanceof Error ? error.message : 'Unable to load photos.'
    }
  }

  const uploadAdminFile = async (
    form: HTMLFormElement,
    endpoint: string,
    statusElement: HTMLElement | null,
  ) => {
    const submit = form.querySelector<HTMLButtonElement>('button[type="submit"]')
    const formData = new FormData(form)
    const user = getCurrentUser()
    if (submit) submit.disabled = true
    if (statusElement) statusElement.textContent = 'Uploading...'
    try {
      const response = await fetch(`${BACKEND_BASE}${endpoint}`, {
        method: 'POST',
        headers: user?.token ? { Authorization: `Bearer ${user.token}` } : {},
        body: formData,
      })
      if (!response.ok) {
        const payload = await response.json().catch(() => null) as { detail?: string } | null
        throw new Error(payload?.detail || `Upload failed: ${response.status}`)
      }
      await response.json()
      form.reset()
      if (statusElement) statusElement.textContent = 'Uploaded successfully.'
      await loadUniversities()
    } catch (error) {
      if (statusElement) statusElement.textContent = error instanceof Error ? error.message : 'Upload failed.'
    } finally {
      if (submit) submit.disabled = false
    }
  }

  if (documentList) {
    void loadUniversities()
    void loadDocuments()
    const documentForm = document.getElementById('document-upload-form') as HTMLFormElement | null
    documentForm?.addEventListener('submit', async (event) => {
      event.preventDefault()
      await uploadAdminFile(
        documentForm,
        '/api/v1/admin/documents',
        document.getElementById('document-upload-status'),
      )
      await loadDocuments()
    })
  }

  if (mediaList) {
    void loadUniversities()
    void loadMedia()
    const mediaForm = document.getElementById('media-upload-form') as HTMLFormElement | null
    mediaForm?.addEventListener('submit', async (event) => {
      event.preventDefault()
      await uploadAdminFile(
        mediaForm,
        '/api/v1/admin/media',
        document.getElementById('media-upload-status'),
      )
      await loadMedia()
    })
  }

  const aiForm = document.getElementById('dashboard-ai-form') as HTMLFormElement | null
  if (aiForm) {
    aiForm.addEventListener('submit', async (event) => {
      event.preventDefault()
      if (aiForm.dataset.busy === 'true') return
      const formData = new FormData(aiForm)
      const question = String(formData.get('question') ?? '').trim()
      if (!question) return

      const chatBox = aiForm.parentElement?.querySelector('.chat-box')
      if (!chatBox) return

      const userMessage = document.createElement('div')
      userMessage.className = 'chat-message user'
      userMessage.textContent = question
      chatBox.appendChild(userMessage)

      const loading = document.createElement('div')
      loading.className = 'chat-message assistant'
      loading.textContent = 'Thinking...'
      chatBox.appendChild(loading)

      const submitButton = aiForm.querySelector<HTMLButtonElement>('button[type="submit"]')
      aiForm.dataset.busy = 'true'
      if (submitButton) submitButton.disabled = true
      try {
        const response = await fetchJson<{ answer: string }>('/api/v1/ai/chat', {
          method: 'POST',
          body: JSON.stringify({ question, language: 'en' }),
        })
        loading.textContent = response.answer
        aiForm.reset()
      } catch (error) {
        loading.textContent = error instanceof Error ? error.message : 'The AI request could not be completed.'
      } finally {
        delete aiForm.dataset.busy
        if (submitButton) submitButton.disabled = false
      }
      chatBox.scrollTop = chatBox.scrollHeight
    })
  }
}

async function handleFormSubmit(event: Event) {
  event.preventDefault()
  const form = event.target as HTMLFormElement
  const mode = form.dataset.mode as 'login' | 'register'
  const formData = new FormData(form)
  const payload: Record<string, string> = {}

  formData.forEach((value, key) => {
    payload[key] = String(value)
  })

  try {
    const path = mode === 'login' ? '/api/v1/auth/login' : '/api/v1/auth/register'
    const data = await fetchJson<{ token: string; user: UserSession }>(path, {
      method: 'POST',
      body: JSON.stringify(payload),
    })

    const user: UserSession = {
      ...data.user,
      token: data.token,
    }
    setCurrentUser(user)
    try {
      await fetchJson<{ associated: number }>('/api/v1/auth/associate-guest', {
        method: 'POST',
        body: '{}',
      })
    } catch {
      // Authentication succeeds; guest history remains available in the browser session.
    }
    window.location.hash = '#dashboard'
  } catch (error) {
    const existing = form.querySelector('.auth-error') as HTMLParagraphElement | null
    const message = error instanceof Error ? error.message : 'Unable to sign in.'
    if (existing) {
      existing.textContent = message
    } else {
      const alert = document.createElement('p')
      alert.className = 'auth-error'
      alert.textContent = message
      form.appendChild(alert)
    }
  }
}

let activeChatConversationId: number | null = null
let activeChatMessages: ChatMessage[] = []
let chatAbortController: AbortController | null = null

function formatChatTime(value: string) {
  if (!value) return ''
  const date = new Date(value.replace(' ', 'T'))
  return Number.isNaN(date.getTime())
    ? ''
    : date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

async function bindChatPage() {
  const messages = document.getElementById('chat-messages')
  const composer = document.getElementById('chat-composer') as HTMLFormElement | null
  const input = document.getElementById('chat-input') as HTMLTextAreaElement | null
  const send = document.getElementById('chat-send') as HTMLButtonElement | null
  const stop = document.getElementById('stop-generating') as HTMLButtonElement | null
  const status = document.getElementById('chat-status')
  const sidebar = document.getElementById('chat-sidebar')
  const conversationList = document.getElementById('conversation-list')
  const search = document.getElementById('conversation-search') as HTMLInputElement | null
  const user = getCurrentUser()

  if (!messages || !composer || !input || !send) return

  const updateQuota = async () => {
    try {
      const data = user
        ? await fetchJson<{ remaining: number | null; used: number; free_limit: number }>('/api/v1/usage')
        : await fetchJson<{ remaining: number }>('/api/v1/guest/session')
      const aiStatus = await fetchJson<{
        chat: { provider: string; model: string; configured: boolean }
      }>('/api/v1/ai/status')
      const remaining = data.remaining ?? 21
      document.getElementById('guest-quota')!.textContent = `${remaining} of 21 free answers`
      document.getElementById('mobile-quota')!.textContent = `${remaining} free`
      if (status) {
        const quotaText = user ? 'Account chat' : `Guest chat · ${remaining} of 21 answers remaining`
        status.textContent = aiStatus.chat.configured
          ? `${quotaText} · ${aiStatus.chat.provider} · ${aiStatus.chat.model}`
          : `${quotaText} · AI provider not configured`
      }
    } catch {
      if (status) status.textContent = 'Guest chat · quota unavailable'
    }
  }

  const renderMessages = () => {
    if (activeChatMessages.length === 0) {
      messages.innerHTML = `
        <div class="chat-welcome">
          <div class="welcome-mark">K</div>
          <h1>What are you studying?</h1>
          <p>Ask a question, summarize a topic, or build a revision plan.</p>
          <div class="welcome-prompts">
            <button type="button" data-prompt="Explain this topic step by step">Explain a topic step by step</button>
            <button type="button" data-prompt="Create a practice quiz for my course">Create a practice quiz</button>
            <button type="button" data-prompt="Help me build a study plan for my exams">Build a study plan</button>
          </div>
        </div>
      `
      bindWelcomePrompts()
      return
    }
    messages.innerHTML = activeChatMessages.map((message) => `
      <article class="chat-turn ${message.role}">
        <div class="turn-avatar">${message.role === 'assistant' ? 'K' : 'Y'}</div>
        <div class="turn-content">
          <div class="turn-meta"><strong>${message.role === 'assistant' ? 'KAMPUS AI' : 'You'}</strong><time>${formatChatTime(message.created_at)}</time></div>
          <div class="turn-text">${message.role === 'assistant' ? marked.parse(message.content) : escapeHtml(message.content)}</div>
          ${message.role === 'assistant' ? `
            <div class="turn-actions">
              <button type="button" class="copy-response" data-content="${escapeHtml(message.content)}">Copy</button>
              <button type="button" class="regenerate-response">Regenerate</button>
            </div>
          ` : ''}
        </div>
      </article>
    `).join('')
    bindMessageActions()
    messages.scrollTop = messages.scrollHeight
  }

  const bindWelcomePrompts = () => {
    messages.querySelectorAll<HTMLButtonElement>('[data-prompt]').forEach((button) => {
      button.addEventListener('click', () => {
        input.value = button.dataset.prompt || ''
        input.focus()
      })
    })
  }

  const escapeHtml = (value: string) => {
    return value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
  }

  const bindMessageActions = () => {
    messages.querySelectorAll<HTMLButtonElement>('.copy-response').forEach((button) => {
      button.addEventListener('click', async () => {
        const value = button.dataset.content || ''
        await navigator.clipboard.writeText(value)
        button.textContent = 'Copied'
      })
    })
    messages.querySelectorAll<HTMLButtonElement>('.regenerate-response').forEach((button) => {
      button.addEventListener('click', () => {
        const lastUser = [...activeChatMessages].reverse().find((message) => message.role === 'user')
        if (lastUser) {
          input.value = lastUser.content
          composer.requestSubmit()
        }
      })
    })
  }

  const loadConversation = async (conversationId: number) => {
    activeChatConversationId = conversationId
    try {
      const data = user
        ? await fetchJson<{ messages: ChatMessage[] }>(`/api/v1/conversations/${conversationId}`)
        : await fetchJson<{ messages: ChatMessage[] }>(`/api/v1/guest/conversations/${conversationId}`)
      activeChatMessages = data.messages
      renderMessages()
    } catch (error) {
      activeChatMessages = []
      renderMessages()
      if (status) status.textContent = error instanceof Error ? error.message : 'Unable to load conversation'
    }
  }

  const loadConversations = async () => {
    if (!conversationList) return
    try {
      const data = user
        ? await fetchJson<{ conversations: ChatConversation[] }>('/api/v1/conversations')
        : await fetchJson<{ conversations: ChatConversation[] }>('/api/v1/guest/conversations')
      renderConversationList(data.conversations)
    } catch {
      conversationList.innerHTML = '<div class="chat-empty-state">Unable to load history</div>'
    }
  }

  const renderConversationList = (conversations: ChatConversation[]) => {
    if (!conversationList) return
    const query = search?.value.trim().toLowerCase() || ''
    const filtered = conversations.filter((conversation) => conversation.title.toLowerCase().includes(query))
    conversationList.innerHTML = filtered.length
      ? filtered.map((conversation) => `
        <div class="conversation-row ${conversation.id === activeChatConversationId ? 'active' : ''}">
          <button type="button" class="conversation-item" data-conversation-id="${conversation.id}">
            <strong>${escapeHtml(conversation.title)}</strong>
            <span>${formatChatTime(conversation.updated_at)}</span>
          </button>
          <button type="button" class="conversation-delete" data-delete-conversation="${conversation.id}" aria-label="Delete conversation">×</button>
        </div>
      `).join('')
      : '<div class="chat-empty-state">No conversations found</div>'
    conversationList.querySelectorAll<HTMLButtonElement>('[data-conversation-id]').forEach((button) => {
      button.addEventListener('click', () => void loadConversation(Number(button.dataset.conversationId)))
    })
    conversationList.querySelectorAll<HTMLButtonElement>('[data-delete-conversation]').forEach((button) => {
      button.addEventListener('click', async () => {
        const conversationId = Number(button.dataset.deleteConversation)
        try {
          const path = user
            ? `/api/v1/conversations/${conversationId}`
            : `/api/v1/guest/conversations/${conversationId}`
          await fetchJson(path, { method: 'DELETE' })
          if (activeChatConversationId === conversationId) {
            activeChatConversationId = null
            activeChatMessages = []
            renderMessages()
          }
          await loadConversations()
        } catch (error) {
          if (status) status.textContent = error instanceof Error ? error.message : 'Unable to delete conversation'
        }
      })
    })
  }

  bindWelcomePrompts()
  await updateQuota()
  await loadConversations()

  search?.addEventListener('input', () => void loadConversations())

  document.getElementById('new-chat-button')?.addEventListener('click', () => {
    activeChatConversationId = null
    activeChatMessages = []
    renderMessages()
  })

  document.getElementById('sidebar-open')?.addEventListener('click', () => sidebar?.classList.add('open'))
  document.getElementById('sidebar-close')?.addEventListener('click', () => sidebar?.classList.remove('open'))

  input.addEventListener('input', () => {
    input.style.height = 'auto'
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`
  })

  const fileInput = document.getElementById('chat-file') as HTMLInputElement | null
  fileInput?.addEventListener('change', async () => {
    const file = fileInput.files?.[0]
    if (!file) return
    if (file.name.toLowerCase().endsWith('.pdf')) {
      if (status) status.textContent = 'Personal PDF chat is pending private-document ingestion.'
      fileInput.value = ''
      return
    }
    if (file.size > 2 * 1024 * 1024) {
      if (status) status.textContent = 'Attachment exceeds the 2 MB text limit.'
      fileInput.value = ''
      return
    }
    const text = await file.text()
    input.value = `${text.slice(0, 1500)}\n\nPlease explain or summarize this attached text.`
    input.focus()
  })

  stop?.addEventListener('click', () => {
    chatAbortController?.abort()
    stop.hidden = true
  })

  composer.addEventListener('submit', async (event) => {
    event.preventDefault()
    const question = input.value.trim()
    if (!question) return

    activeChatMessages.push({
      id: Date.now(),
      role: 'user',
      content: question,
      sources: null,
      created_at: new Date().toISOString(),
    })
    renderMessages()
    input.value = ''
    input.style.height = 'auto'
    send.disabled = true
    if (stop) stop.hidden = false

    const assistantPlaceholder: ChatMessage = {
      id: Date.now() + 1,
      role: 'assistant',
      content: 'Thinking...',
      sources: null,
      created_at: new Date().toISOString(),
    }
    activeChatMessages.push(assistantPlaceholder)
    renderMessages()

    chatAbortController = new AbortController()
    try {
      const path = user ? '/api/v1/ai/chat' : '/api/v1/guest/chat'
      const response = await fetchJson<{ conversation_id: number; answer: string; sources?: unknown }>(path, {
        method: 'POST',
        body: JSON.stringify({
          question,
          language: 'en',
          conversation_id: activeChatConversationId,
        }),
      })
      activeChatConversationId = response.conversation_id
      assistantPlaceholder.content = response.answer
      assistantPlaceholder.sources = JSON.stringify(response.sources || [])
      await updateQuota()
      await loadConversations()
      renderMessages()
    } catch (error) {
      const aborted = error instanceof DOMException && error.name === 'AbortError'
      assistantPlaceholder.content = aborted
        ? 'Response cancelled. No successful answer was recorded.'
        : error instanceof Error
          ? `${error.message}\n\nYou can retry this question.`
          : 'The AI request failed. You can retry.'
      renderMessages()
    } finally {
      send.disabled = false
      if (stop) stop.hidden = true
      chatAbortController = null
    }
  })
}

function render() {
  const route = getHashRoute()
  const page = getHashPage()
  const section = route.section
  const app = document.querySelector<HTMLDivElement>('#app')!

  if (page === 'login') {
    app.innerHTML = renderAuthPage('login')
    const form = document.getElementById('auth-form') as HTMLFormElement | null
    form?.addEventListener('submit', handleFormSubmit)
    return
  }

  if (page === 'register') {
    app.innerHTML = renderAuthPage('register')
    const form = document.getElementById('auth-form') as HTMLFormElement | null
    form?.addEventListener('submit', handleFormSubmit)
    return
  }

  if (page === 'dashboard') {
    void renderDashboardPage(String(section))
    return
  }

  if (page === 'chat') {
    app.innerHTML = renderChatPage()
    void bindChatPage()
    return
  }

  const landingSections = new Set(['home', 'features', 'ai', 'how-it-works', 'pricing', 'faq'])
  if (landingSections.has(page)) {
    app.innerHTML = renderLandingPage()
    requestAnimationFrame(() => {
      if (page === 'home') {
        window.scrollTo({ top: 0 })
      } else {
        document.getElementById(page)?.scrollIntoView({ behavior: 'smooth' })
      }
    })
    return
  }

  const content = {
    home: renderLandingPage(),
    about: renderPublicInfoPage({
      eyebrow: 'About KAMPUS AI',
      title: 'A practical AI study partner for university life.',
      description: 'KAMPUS AI helps students understand course topics, work with study materials, and prepare for assessments in one focused learning workspace.',
      cards: [
        { title: 'Learning comes first', description: 'Get step-by-step explanations and follow-up guidance that supports understanding, not just quick answers.' },
        { title: 'Grounded in course material', description: 'Use authorized university documents as context and review the sources behind document-based answers.' },
        { title: 'Built for local learners', description: 'Choose English or Amharic support and use learning tools designed around university study.' },
      ],
      actionLabel: 'Try the AI tutor',
      actionHref: '#chat',
    }),
    students: renderPublicInfoPage({
      eyebrow: 'For students',
      title: 'Make your next study session count.',
      description: 'Use a single workspace to review difficult concepts, turn notes into revision material, and practice before exams.',
      cards: [
        { title: 'Understand the topic', description: 'Ask the tutor to explain a concept clearly, use examples, or break an idea into smaller steps.' },
        { title: 'Study from your materials', description: 'Attach a PDF or text file to ask focused questions about your own notes and course content.' },
        { title: 'Practice with purpose', description: 'Generate practice questions, review explanations, and plan what to revise next.' },
      ],
      actionLabel: 'Start a study chat',
      actionHref: '#chat',
    }),
    lecturers: renderPublicInfoPage({
      eyebrow: 'For lecturers',
      title: 'Support teaching with useful AI learning tools.',
      description: 'Help students revisit course concepts and practice independently while keeping course materials and academic judgement at the center.',
      cards: [
        { title: 'Reinforce key concepts', description: 'Students can ask for alternative explanations and examples when they need another way into a topic.' },
        { title: 'Encourage active recall', description: 'Practice questions and guided study plans help learners prepare between classes.' },
        { title: 'Keep course context clear', description: 'When approved materials are available, document-based answers can reference those sources for review.' },
      ],
      actionLabel: 'Explore the AI tutor',
      actionHref: '#chat',
    }),
    contact: renderPublicInfoPage({
      eyebrow: 'Help and support',
      title: 'Find the right help for your study workspace.',
      description: 'KAMPUS AI is a learning assistant. For institution-specific account access or academic policies, your university remains the official source.',
      cards: [
        { title: 'Account access', description: 'If your university manages your account, contact its administrator for access or profile changes.' },
        { title: 'Course materials', description: 'Ask your lecturer or university administrator which approved documents are available for AI-assisted study.' },
        { title: 'AI responses', description: 'Check important academic information against course materials and ask follow-up questions when an explanation is unclear.' },
      ],
      actionLabel: 'Open the AI tutor',
      actionHref: '#chat',
    }),
  }[page] ?? renderLandingPage()

  app.innerHTML = content
}

function bindMobileMenu() {
  const button = document.getElementById('mobile-menu-button') as HTMLButtonElement | null
  const navigation = document.getElementById('main-navigation')
  if (!button || !navigation) return
  button.addEventListener('click', () => {
    const open = button.getAttribute('aria-expanded') === 'true'
    button.setAttribute('aria-expanded', String(!open))
    navigation.classList.toggle('open', !open)
  })
  navigation.querySelectorAll('a').forEach((link) => {
    link.addEventListener('click', () => {
      button.setAttribute('aria-expanded', 'false')
      navigation.classList.remove('open')
    })
  })
}

window.addEventListener('hashchange', () => {
  render()
  bindMobileMenu()
})

if (!window.location.hash) {
  window.history.replaceState(null, '', '#chat')
}
render()
bindMobileMenu()
