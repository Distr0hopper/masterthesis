import type { ComponentFlowNode } from '../types';

/**
 * The components the palette ranks against, in the order they count: the selected node's
 * first - selecting a node is how the user says where to build on - then every other node's,
 * most recently added first, the best guess without a selection. Each component once, at
 * its highest place; a deleted one (`missing`) has no ports to rank against.
 */
export function rankAgainstOrder(
  nodes: ComponentFlowNode[],
  selectedNodeId: string | null,
  missing: ReadonlySet<string>,
): string[] {
  const selected = nodes.find((node) => node.id === selectedNodeId);
  const ordered = [...(selected ? [selected] : []), ...[...nodes].reverse().filter((node) => node !== selected)];
  return [...new Set(ordered.map((node) => node.data.componentId))].filter((componentId) => !missing.has(componentId));
}
