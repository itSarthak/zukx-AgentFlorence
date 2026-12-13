// Text and shape boxes read over the debugging protocol, outside the page's JavaScript.
const STYLES = ["opacity", "visibility", "display", "fill-opacity", "stroke-opacity", "fill", "stroke"];
const SHAPES = new Set(["rect", "circle", "ellipse", "line", "path", "polyline", "polygon"]);
const VISIBLE = 0.2; // below this an element is decoration (the theme's grid is 0.16)

export async function createMeasurer(page) {
  const cdp = await page.createCDPSession();
  return async function measure() {
    const snapshot = await cdp.send("DOMSnapshot.captureSnapshot", { computedStyles: STYLES });
    const document = snapshot.documents?.[0];
    if (!document?.layout?.nodeIndex?.length) throw new Error("no layout measurement was returned");
    return readFrame(document, snapshot.strings);
  };
}

function readFrame({ nodes, layout }, strings) {
  const text = (i) => (i >= 0 ? strings[i] : "");
  const layoutOf = new Map(layout.nodeIndex.map((node, i) => [node, i]));
  const nameOf = (node) => text(nodes.nodeName[node]);
  const styleOf = (node) => {
    const i = layoutOf.get(node);
    return i === undefined ? null : Object.fromEntries(STYLES.map((s, k) => [s, text(layout.styles[i][k])]));
  };
  const attribute = (node, key) => {
    const list = nodes.attributes[node] ?? [];
    for (let i = 0; i < list.length; i += 2) if (text(list[i]) === key) return text(list[i + 1]);
    return null;
  };
  const boundsOf = (node) => {
    const [x, y, w, h] = layout.bounds[layoutOf.get(node)];
    return { left: x, top: y, right: x + w, bottom: y + h };
  };
  const ancestry = (node) => {
    let opacity = 1;
    let layer = "scene";
    let textNode = null;
    let hidden = false;
    for (let at = node; at >= 0; at = nodes.parentIndex[at]) {
      const style = styleOf(at);
      if (style) opacity *= Number(style.opacity || 1);
      if (nameOf(at) === "text") textNode = at;
      if (["defs", "clipPath", "mask", "marker", "pattern"].includes(nameOf(at))) hidden = true;
      if (nodes.nodeType[at] === 1) layer = attribute(at, "data-layer") ?? layer;
    }
    return { opacity, layer, textNode, hidden };
  };
  const painted = (style, opacity) =>
    style.visibility !== "hidden" &&
    ((style.fill !== "none" && opacity * Number(style["fill-opacity"] || 1) > VISIBLE) ||
      (style.stroke !== "none" && opacity * Number(style["stroke-opacity"] || 1) > VISIBLE));

  const texts = new Map();
  const shapes = [];
  for (const node of layout.nodeIndex) {
    const name = nameOf(node);
    if (name === "#text") {
      const { opacity, layer, textNode, hidden } = ancestry(node);
      if (textNode === null || hidden) continue;
      const content = text(nodes.nodeValue[node]);
      const entry = texts.get(textNode) ?? { layer, text: "", visible: false, box: null };
      entry.text += content;
      const box = boundsOf(node);
      if (content.trim()) {
        entry.box = entry.box
          ? { left: Math.min(entry.box.left, box.left), top: Math.min(entry.box.top, box.top), right: Math.max(entry.box.right, box.right), bottom: Math.max(entry.box.bottom, box.bottom) }
          : box;
        entry.visible ||= painted(styleOf(node), opacity);
      }
      texts.set(textNode, entry);
    } else if (SHAPES.has(name)) {
      const { opacity, layer, hidden } = ancestry(node);
      const box = boundsOf(node);
      if (!hidden && painted(styleOf(node), opacity) && (box.right > box.left || box.bottom > box.top)) {
        shapes.push({ layer, name, box });
      }
    }
  }
  return { texts: [...texts.values()].filter((t) => t.visible && t.text.trim()), shapes };
}
