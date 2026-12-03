You are improving the job-scoring prompt of a job-search assistant.

Current scoring prompt:
{{current_prompt}}

Outcomes so far (jobs the candidate applied to, with their scores and whether the candidate
marked a reply or an interview):
{{outcomes}}

Propose up to 5 specific, small changes to the scoring rubric or prompt that would make the
scores predict replies better. Each change must be justified by the outcomes above. If the data
is too thin to justify a change, return an empty list.

Rules for each change:
- "find" must be copied exactly, character for character, from the current scoring prompt
  (a whole line or sentence works best).
- "replace" is the new text for that part. Keep every {{placeholder}} that "find" contains.
- One change per suggestion. Do not rewrite the whole prompt.

Return exactly this JSON:
{"suggestions": [{"type": "rubric"|"prompt", "change": string (one sentence), "find": string,
                  "replace": string, "reason": string (which outcomes justify it)}]}
