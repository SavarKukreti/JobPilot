Convert the resume text below into structured JSON.

Rules:
- Copy facts exactly as written. Do not invent, infer, upgrade or "improve" anything.
- Keep every bullet, skill, date, number, title and certification that appears in the text.
- If a field is missing in the text, use null (or [] for lists). Never guess.
- Dates: keep the wording used in the resume (for example "Jun 2025" or "2022 – 2026").

Return exactly this JSON shape:
{
  "name": string,
  "contact": {"email": string|null, "phone": string|null, "location": string|null,
              "linkedin": string|null, "github": string|null, "portfolio": string|null},
  "summary": string|null,
  "skills": [{"category": string, "items": [string]}],
  "education": [{"institution": string, "degree": string|null, "field": string|null,
                 "start": string|null, "end": string|null, "grade": string|null, "location": string|null}],
  "experience": [{"title": string, "company": string, "location": string|null,
                  "start": string|null, "end": string|null, "bullets": [string]}],
  "projects": [{"name": string, "tech": [string], "link": string|null, "bullets": [string]}],
  "certifications": [{"name": string, "issuer": string|null, "date": string|null}],
  "achievements": [string],
  "other_sections": [{"heading": string, "items": [string]}]
}

Resume text:
{{resume_text}}
