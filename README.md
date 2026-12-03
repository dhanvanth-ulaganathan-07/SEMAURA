<p align="center">
  <img src="assets/semaura-banner.jpeg" alt="SEMAURA — Your syllabus. Your AI. Your exam." width="100%">
</p>
SEMAURA

Your syllabus. Your AI. Your exam.

SEMAURA is an AI-powered academic learning and exam preparation platform designed to help students organize their syllabus, understand concepts, practice questions, analyze previous-year question papers, and prepare for examinations through a unified study workspace.

Features

1. Syllabus Intelligence

- Upload and process syllabus PDFs.
- Extract subjects, units, topics, and subtopics.
- Explore and manage structured syllabus content.

2. AI Study Workspace

- Understand concepts with AI-generated explanations.
- Generate 2-mark, 8-mark, and 16-mark answers.
- Generate important practice questions.
- Create revision notes.
- Ask contextual follow-up questions.
- Save answers and access conversation history.

3. Study Materials

- Upload academic documents.
- Organize materials by subject and unit.
- Extract and preview supported document content.
- Search and manage uploaded resources.

4. Previous Year Question Paper Intelligence

- Upload previous-year question papers.
- Extract and organize questions.
- Explore repeated questions and patterns.
- Analyze questions by subject and marks.
- Map questions to syllabus topics where possible.

5. Question Intelligence

- Maintain a centralized question bank.
- Generate questions using available academic context.
- Create practice sets.
- Attempt questions and review results.
- Track practice performance.

6. Progress Intelligence

- Track syllabus coverage and topic mastery.
- Identify weak topics.
- Review practice performance.
- Maintain study activity records.

7. Exam Rescue

- Create personalized exam preparation plans.
- Generate daily study schedules.
- Track completed, skipped, and reopened tasks.
- Replan schedules when preparation changes.

8. User Accounts and Administration

- Individual student accounts.
- Personal academic workspaces.
- Secure authentication and session management.
- Role-based administrator access.
- User management through the admin panel.

Technology Stack

Layer| Technologies
Frontend| React, TypeScript, Vite
Styling| CSS
Backend| Python, Flask
Database| SQLite
AI Integration| Gemini API
PDF Processing| PyMuPDF
Document Processing| python-docx and text extraction
Machine Learning| scikit-learn
Authentication| Password hashing and server-side sessions

Project Structure

SEMAURA/
├── backend/
│   ├── models/
│   ├── routes/
│   ├── services/
│   ├── tests/
│   ├── database/
│   ├── config.py
│   └── app.py
│
├── src/
│   ├── components/
│   ├── pages/
│   ├── styles/
│   └── ...
│
├── index.html
├── package.json
├── README.md
└── .gitignore

Getting Started

Prerequisites

Install the following:

- Python 3.10 or later
- Node.js and npm
- Git

1. Clone the repository

git clone https://github.com/dhanvanth-ulaganathan-07/SEMAURA.git
cd SEMAURA

2. Install frontend dependencies

npm install

3. Configure the backend

Create and activate a Python virtual environment:

Windows PowerShell

cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1

Install backend dependencies:

pip install -r requirements.txt

4. Configure environment variables

Create "backend/.env" using "backend/.env.example" as the template.

Configure the required values, including:

- Flask server configuration
- Frontend origins
- Database and storage settings
- AI provider configuration
- Initial administrator password
- Initial student password

Keep all real credentials in "backend/.env". Never commit API keys or passwords to GitHub.

5. Run the backend

From the "backend" directory:

python app.py

6. Run the frontend

Open a second terminal in the project root:

npm run dev

Open the local Vite URL displayed in your terminal, usually:

http://localhost:5173

Testing

Run frontend production build:

npm run build

Run backend tests:

cd backend
python -m unittest discover -s tests

Security

- Passwords are stored using password hashing.
- API access is protected through authentication.
- Student data is scoped to individual accounts.
- AI credentials are kept on the backend.
- Environment files, databases, and uploaded private materials are excluded from version control.

Important Notes

- AI-generated answers should be reviewed for academic accuracy.
- Practice questions are preparation resources, not guaranteed examination predictions.
- Previous-year question analysis depends on the quality and completeness of uploaded papers.
- AI features require valid provider configuration.

Project Status

SEMAURA is under active development. Features and capabilities may evolve as development continues.

---

SEMAURA — Your syllabus. Your AI. Your exam.