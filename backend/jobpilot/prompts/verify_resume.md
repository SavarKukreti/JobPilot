Check a tailored resume against the master resume it came from.

The tailored resume below ends with a list called "Lines to check", one line per row as
"path: text". For every one of those lines, find the content in the master resume that
supports it. A line is supported only if every fact in it (skills, tools, employers, dates,
numbers, titles, certifications, results) appears in the master resume. Rephrasing,
shortening and reordering are fine. New facts are not.

Master resume (JSON):
{{master_resume}}

Tailored resume (JSON) and the lines to check:
{{tailored_resume}}

Return exactly this JSON, with one item for every line in "Lines to check" (use its path):
{"items": [{"path": string, "text": string, "supported": boolean,
            "source": string|null (the master-resume path that supports it),
            "issue": string|null (what is not supported, if anything)}]}
