// Safe area, no overlapping text, nothing essential in the bottom 300 px (FR-014).
const SAFE = { left: 80, right: 1000, bottom: 1620 };
const SLACK = 1.5;
const TRIM = 0.14; // a text box includes ascent and descent the glyphs do not fill

const trimmed = ({ left, top, right, bottom }) => {
  const cut = (bottom - top) * TRIM;
  return { left, top: top + cut, right, bottom: bottom - cut };
};
const round = (box) => Object.fromEntries(Object.entries(box).map(([k, v]) => [k, Math.round(v)]));
const label = (t) => `"${t.text.trim().slice(0, 40)}"`;

export function layoutProblems({ texts, shapes }) {
  const problems = [];
  for (const t of texts) {
    if (!t.box) problems.push({ message: `${label(t)} could not be measured` });
    else if (t.box.left < SAFE.left - SLACK || t.box.right > SAFE.right + SLACK || t.box.top < -SLACK) {
      problems.push({ message: `text ${label(t)} is outside x ${SAFE.left}-${SAFE.right}`, box: round(t.box) });
    } else if (trimmed(t.box).bottom > SAFE.bottom) {
      problems.push({ message: `text ${label(t)} is below y ${SAFE.bottom}`, box: round(t.box) });
    }
  }
  for (const shape of shapes) {
    if (shape.box.bottom > SAFE.bottom + SLACK) {
      problems.push({ message: `a ${shape.name} is below y ${SAFE.bottom}`, box: round(shape.box) });
    }
  }
  const boxes = texts.filter((t) => t.box).map((t) => ({ ...t, box: trimmed(t.box) }));
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i].box;
      const b = boxes[j].box;
      const width = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const height = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (width > 4 && height > 4) {
        problems.push({ message: `text ${label(boxes[i])} overlaps ${label(boxes[j])}`, box: round(a) });
      }
    }
  }
  return problems;
}
