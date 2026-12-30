# What we learned

Short lessons from building SiteTailor with small local models in December 2026. Read them before changing a prompt or a check, and add yours: what happened, and what changed.

## What a small model can and cannot do
- **It chooses well and codes badly.** Asked to edit code, `qwen3.5:9b` did 6 of 24 unseen change requests. Choosing from a list that code carries out, it did 18 of 24. It built none of 12 premium features by itself.
- **A rule the answer format enforces beats asking again.** Putting allowed fonts and quotes into the answer schema ended most failed designs.
- **It cannot do contrast maths.** Code shifts a colour's lightness until it is readable.
- **A longer prompt is not a better prompt.** The design prompt is about 100 tokens below its 8k limit. A new line has to replace an old one, or become a check.
- **Banning a font moves the habit** to the next font.

## Truth
- The model invents addresses, phone numbers, opening hours, reviews and awards. Asking it not to is not enough.
- A list of forbidden claims does not work, because the wording is endless. We allow the owner's words plus neutral ones, and flag the rest.
- Words are checked, not meaning. "Fresh sourdough for weddings" passed although the owner said that only of cakes. **Owners must still read their page.**
- Thin descriptions give thin pages. One sentence per service from the owner helped more than any prompt change.

## Checks
- "It builds" is not "it did what was asked": of 27 failed change requests, 15 built without an error. A change that alters nothing on the page is now reported as not done.
- Every check can be green on an ugly page. In a blind comparison the sites of a single prompt won at first, although all of them failed our checks.
- The model once "fixed" pale text by making it invisible, and an unsafe line by deleting the words beside it. The before-and-after comparison catches both.
- Do not judge a change on the cases that were picked for failing before it. Most of one large gain was chance.

## Design
- Sites looked alike because of the template, not the model. A layout and a drawing for each trade changed that.
- Large areas in a strong brand colour put people off. Neutral backgrounds with the colour on what matters did better.
- A stock sentence repeated on every site is worse than no sentence.

## Languages
- The 9B model kept translating the business name. Another model, used only for translation, did not.
- Checks prove the script, the numbers and the name, not the wording. A fluent reader is needed for every site.

## Practical
- One model at a time fits in 8 GB of graphics memory; loading it takes about 5 seconds after the first time.
- On battery, a laptop may silently run the model on the processor, about eight times slower.
- `npm` writes `node_modules/.package-lock.json` last. Without that file, an install was cut off.
- Astro's own dependencies sometimes get a security notice overnight, and then every site fails the check at once. Look there first.
