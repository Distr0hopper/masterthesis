import type { Edge } from '@xyflow/react';
import { ParameterDirection, type ParameterDisplayModel } from '@/api/components';
import { COMPONENT_EDGE_TYPE } from '../types';
import type { ComponentFlowNode } from '../types';

export const DEFAULT_WORKFLOW_NAME = 'untitled-workflow';

export interface CanvasState {
  nodes: ComponentFlowNode[];
  edges: Edge[];
}

export interface ParsedCanvasState extends CanvasState {
  /** nodes thrown away because they no longer match the expected shape */
  droppedNodeCount: number;
  /** edges thrown away because an endpoint node is gone */
  droppedEdgeCount: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/**
 * Shape check for one persisted node. `canvasState` is opaque to the backend, so a stored
 * canvas may have been written by an older build whose ComponentNodeData looked different;
 * a node missing `parameters` would break type-checking and ranking in confusing ways later.
 */
function isValidNode(value: unknown): value is ComponentFlowNode {
  if (!isRecord(value)) return false;
  const { id, type, position, data } = value;

  if (typeof id !== 'string' || id.length === 0) return false;
  if (type !== 'componentNode') return false;
  if (!isRecord(position) || typeof position.x !== 'number' || typeof position.y !== 'number') return false;
  if (!isRecord(data)) return false;

  return typeof data.componentId === 'string' && typeof data.label === 'string' && Array.isArray(data.parameters);
}

/**
 * Edges must name the concrete ports they join. Canvases saved before per-port handles
 * existed carry `source`/`target` only, which no longer identifies a connection: a node
 * has several File outputs, so there is no honest way to infer which one was meant.
 * Those edges are dropped rather than guessed at - a wrong guess would silently produce
 * the wrong CWL on export.
 */
function isValidEdge(value: unknown): value is Edge {
  if (!isRecord(value)) return false;
  return (
    typeof value.id === 'string' &&
    typeof value.source === 'string' &&
    typeof value.target === 'string' &&
    typeof value.sourceHandle === 'string' &&
    typeof value.targetHandle === 'string'
  );
}

function readDomains(data: Record<string, unknown>): string[] {
  if (Array.isArray(data.domains)) {
    return data.domains.filter((domain): domain is string => typeof domain === 'string');
  }
  return typeof data.domain === 'string' ? [data.domain] : [];
}

function normalizeNode(node: ComponentFlowNode): ComponentFlowNode {
  const data = node.data as Record<string, unknown>;

  const parameterValues: Record<string, string> = {};
  if (isRecord(data.parameterValues)) {
    for (const [key, value] of Object.entries(data.parameterValues)) {
      if (typeof value === 'string') parameterValues[key] = value;
    }
  }

  // every node ran a tool until workflows could be nested - an older canvas carries no kind
  const kind = data.kind === 'workflow' ? 'workflow' : 'tool';

  return { ...node, data: { ...node.data, kind, domains: readDomains(data), parameterValues } };
}

/** What the editor sends to the API: the whole canvas as one JSON string. */
export function serializeCanvasState(nodes: ComponentFlowNode[], edges: Edge[]): string {
  return JSON.stringify({ nodes, edges } satisfies CanvasState);
}

/**
 * What a Save would change, as one comparable string: the name as it would be saved, each
 * node's place and settings, each edge's ports. Leaves out what React Flow adds on its own
 * (selection, measured size, dragging), so clicking around never counts as an edit.
 */
export function canvasFingerprint(name: string, nodes: ComponentFlowNode[], edges: Edge[]): string {
  return JSON.stringify({
    name: name.trim() || DEFAULT_WORKFLOW_NAME,
    nodes: nodes.map(({ id, type, position, data }) => ({ id, type, position, data })),
    edges: edges.map(({ id, source, target, sourceHandle, targetHandle }) => ({
      id,
      source,
      target,
      sourceHandle,
      targetHandle,
    })),
  });
}

/**
 * The canvas with every node's ports as its component has them now, not as they were when
 * the node was dropped: a draft workflow (never published, or unpublished again) changes
 * its ports in place on every sync. A node whose component isn't in `current` (deleted -
 * flagged separately) keeps its copy. An edge whose port is gone is dropped and counted, like one of a malformed canvas -
 * drawn, it would show a connection the backend refuses on save. Pure, like the parser.
 */
export function refreshPorts(
  canvas: CanvasState,
  current: Record<string, ParameterDisplayModel[]>,
): CanvasState & { droppedEdgeCount: number } {
  const nodes = canvas.nodes.map((node) => {
    const parameters = current[node.data.componentId];
    return parameters ? { ...node, data: { ...node.data, parameters } } : node;
  });
  const ports = new Map(nodes.map((node) => [node.id, node.data.parameters]));
  const has = (nodeId: string, name: string | null | undefined, direction: ParameterDirection) =>
    (ports.get(nodeId) ?? []).some((p) => p.name === name && p.direction === direction);
  const edges = canvas.edges.filter(
    (edge) =>
      has(edge.source, edge.sourceHandle, ParameterDirection.OUTPUT) &&
      has(edge.target, edge.targetHandle, ParameterDirection.INPUT),
  );
  return { nodes, edges, droppedEdgeCount: canvas.edges.length - edges.length };
}

/**
 * Parse a stored `canvasState` string back into a usable canvas, dropping anything
 * malformed rather than failing the whole restore. Returns null when the payload is not
 * even readable JSON. Pure - no React, no network - so it is directly unit-testable.
 */
export function parseCanvasState(raw: string): ParsedCanvasState | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!isRecord(parsed)) return null;

  const rawNodes = Array.isArray(parsed.nodes) ? parsed.nodes : [];
  const rawEdges = Array.isArray(parsed.edges) ? parsed.edges : [];

  const nodes = rawNodes.filter(isValidNode).map(normalizeNode);
  const nodeIds = new Set(nodes.map((n) => n.id));
  // an edge pointing at a dropped node would render as a dangling connection, so
  // surviving edges must have both endpoints still on the canvas
  const edges = rawEdges
    .filter((edge) => isValidEdge(edge) && nodeIds.has(edge.source) && nodeIds.has(edge.target))
    // force the custom edge type: a canvas saved before it existed carries the built-in
    // 'smoothstep', which renders fine but has no delete button
    .map((edge) => ({ ...edge, type: COMPONENT_EDGE_TYPE }));

  return {
    nodes,
    edges,
    droppedNodeCount: rawNodes.length - nodes.length,
    droppedEdgeCount: rawEdges.length - edges.length,
  };
}
