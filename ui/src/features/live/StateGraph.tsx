import { Pause } from "lucide-react";

import type { Graph } from "../../api/client";

const WIDTH = 320;
const BOX = 196;
const HEIGHT = 36;
const GAP = 48;
const MARGIN = (WIDTH - BOX) / 2;

const TERMINALS: Record<string, string> = { __start__: "START", __end__: "END" };
export const label = (step: string) => step.replaceAll("_", " ");

/** The workflow as LangGraph has it: a column of nodes, with the routed jumps drawn beside it. */
export function StateGraph({ graph, states, again = [], selected, onSelect }: {
  graph: Graph;
  states: Record<string, string>;
  /** Nodes entered more than once, which is what shows a jump back was taken. */
  again?: string[];
  selected: string | null;
  onSelect: (node: string | null) => void;
}) {
  const order = ["__start__", ...graph.nodes.map((n) => n.id), "__end__"];
  const top = (id: string) => order.indexOf(id) * GAP;
  const height = (order.length - 1) * GAP + HEIGHT;
  const kinds = Object.fromEntries(graph.nodes.map((n) => [n.id, n.kind]));
  const done = (id: string) => id === "__start__" || states[id] === "succeeded" || states[id] === "reused";
  const taken = (source: string, target: string) => {
    if (!done(source)) return false;
    const span = order.indexOf(target) - order.indexOf(source);
    if (span === 1) return target === "__end__" || Boolean(states[target]);
    return span < 0 && again.includes(target);
  };

  const path = (source: string, target: string) => {
    const span = order.indexOf(target) - order.indexOf(source);
    if (span === 1) return `M ${WIDTH / 2} ${top(source) + HEIGHT} V ${top(target)}`;
    // Jumps back run down the right, jumps ahead down the left, longer ones further out.
    const right = span < 0;
    const edge = right ? MARGIN + BOX : MARGIN;
    const out = edge + (right ? 1 : -1) * Math.min(MARGIN - 6, 20 + Math.abs(span) * 4);
    const from = top(source) + HEIGHT / 2;
    const to = top(target) + HEIGHT / 2;
    return `M ${edge} ${from} C ${out} ${from}, ${out} ${from}, ${out} ${from + Math.sign(span) * 24} V ${to - Math.sign(span) * 24} C ${out} ${to}, ${out} ${to}, ${edge} ${to}`;
  };

  return (
    <div className="graph" style={{ width: WIDTH, height }} role="group" aria-label="Workflow graph">
      <svg width={WIDTH} height={height} aria-hidden="true">
        <defs>
          <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M0 0 L8 4 L0 8 z" fill="context-stroke" />
          </marker>
        </defs>
        {graph.edges.map(({ source, target, conditional }) => (
          <path
            key={`${source}-${target}`}
            data-edge={`${source}-${target}`}
            d={path(source, target)}
            className={`edge${conditional ? " conditional" : ""}${taken(source, target) ? " taken" : ""}`}
            markerEnd="url(#arrow)"
          />
        ))}
      </svg>
      {order.map((id) => {
        const style = { top: top(id), left: MARGIN, width: BOX, height: HEIGHT };
        if (TERMINALS[id]) {
          return <div key={id} className="node terminal" style={style}>{TERMINALS[id]}</div>;
        }
        const state = states[id] ?? "pending";
        return (
          <button
            key={id}
            type="button"
            className={`node ${state} ${kinds[id]}${selected === id ? " selected" : ""}`}
            style={style}
            aria-label={`${id}: ${state}`}
            aria-pressed={selected === id}
            onClick={() => onSelect(selected === id ? null : id)}
          >
            <span>{kinds[id] === "pause" && <Pause size={11} aria-hidden="true" />} {label(id)}</span>
            <small>{kinds[id] === "placeholder" ? "not built yet" : state}</small>
          </button>
        );
      })}
    </div>
  );
}
