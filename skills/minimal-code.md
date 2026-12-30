<!-- Adapted in our own words from Ponytail, https://github.com/DietrichGebert/ponytail (MIT, see LICENSES/ponytail-MIT.txt) and multica-ai/andrej-karpathy-skills, https://github.com/multica-ai/andrej-karpathy-skills (MIT, see LICENSES/karpathy-skills-MIT.txt). Changed: cut to rules for search/replace edits. -->
# Minimal edits

- Change only what the request asks. Leave every other line, class and file as it is: no reformatting, renaming or reordering.
- Before adding markup, check whether an existing class, prop or component already does it; reuse it.
- Prefer changing a class to adding a wrapper element. Prefer Tailwind classes to new CSS, and CSS to scripts. Add no script unless the request needs one.
- Keep each `search` short but unique: the line you change plus one or two neighbouring lines.
- If the request can be read two ways, make the smaller, more literal change.
- Never remove alt text, labels, aria attributes, focus styles or validation to make an edit smaller.
