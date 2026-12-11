CREATE TABLE IF NOT EXISTS institutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    country TEXT DEFAULT 'Ethiopia',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    institution_id INTEGER,
    institution TEXT NOT NULL DEFAULT 'Addis Ababa University',
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL DEFAULT 'password123',
    role TEXT NOT NULL CHECK(role IN ('super_admin', 'university_admin', 'department_head', 'lecturer', 'student')),
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (institution_id) REFERENCES institutions(id)
);

CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    institution_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    head_user_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (institution_id) REFERENCES institutions(id),
    FOREIGN KEY (head_user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    department_id INTEGER,
    code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    lecturer TEXT NOT NULL DEFAULT 'Unknown Lecturer',
    lecturer_id INTEGER,
    students INTEGER NOT NULL DEFAULT 0,
    semester TEXT NOT NULL DEFAULT 'Semester I',
    credits INTEGER NOT NULL DEFAULT 3,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (department_id) REFERENCES departments(id),
    FOREIGN KEY (lecturer_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS enrollments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    course_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'enrolled',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(student_id, course_id),
    FOREIGN KEY (student_id) REFERENCES users(id),
    FOREIGN KEY (course_id) REFERENCES courses(id)
);

CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    due_date TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (course_id) REFERENCES courses(id)
);

CREATE TABLE IF NOT EXISTS announcements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    institution_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    audience TEXT NOT NULL DEFAULT 'all',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (institution_id) REFERENCES institutions(id)
);

CREATE TABLE IF NOT EXISTS ai_interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    prompt TEXT NOT NULL,
    response TEXT NOT NULL,
    module TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

INSERT OR IGNORE INTO institutions (id, name, code, country) VALUES
    (1, 'Addis Ababa University', 'AAU', 'Ethiopia'),
    (2, 'Hawassa University', 'HU', 'Ethiopia');

INSERT OR IGNORE INTO users (id, institution_id, full_name, email, role) VALUES
    (1, 1, 'Super Admin', 'admin@aau.edu.et', 'super_admin'),
    (2, 1, 'Marta Bekele', 'marta@aau.edu.et', 'university_admin'),
    (3, 1, 'Daniel Tesfaye', 'daniel@aau.edu.et', 'department_head'),
    (4, 1, 'Selam Worku', 'selam@aau.edu.et', 'lecturer'),
    (5, 1, 'Abel Kassa', 'abel@aau.edu.et', 'student');
