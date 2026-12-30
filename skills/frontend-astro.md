<!-- Written for this project. A few checks follow ideas in Vercel's web-design-guidelines, https://github.com/vercel-labs/agent-skills (MIT, see LICENSES/vercel-agent-skills-MIT.txt). -->
# Astro + Tailwind site conventions

Structure:
- Exactly one h1 (in the hero). Each section has one h2; h3 only inside a section. Keep landmarks (header, main, footer) as they are.
- Text that comes from props or site.json stays a prop; do not hard-code it into markup.
- Links go somewhere (`<a href>`); buttons do something. Keep visible focus: never remove outlines or `focus-visible` styles.

Colour pairs that are guaranteed readable:
- `text-ink` on `bg-surface` or `bg-tint`; `text-primary` on `bg-surface`; `text-surface` on `bg-primary` or `bg-ink`; `text-muted` only for large or secondary text on `bg-surface`.
- `accent` is for borders, rules and small shapes, never for body text.

Layout:
- Mobile first: base classes for small screens, then `md:` and `lg:` for wider ones.
- No fixed pixel widths on content; limit text width with `max-w-prose` or similar; `text-balance` suits headings.
- Use the spacing scale (`p-4`, `gap-6`, `py-16`); keep spacing consistent between sections.

Images: use astro:assets `Image` with real alt text (empty alt only for decoration) and width and height.

Motion: put any transition behind `motion-safe:`; nothing moves by default.
