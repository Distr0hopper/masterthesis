import { describe, expect, it } from 'vitest';
import { rankAgainstOrder } from './rankAgainst';
import type { ComponentFlowNode } from '../types';

const node = (id: string, componentId: string) =>
  ({
    id,
    type: 'componentNode',
    position: { x: 0, y: 0 },
    data: { componentId, kind: 'tool', label: id, domains: [], parameters: [], parameterValues: {} },
  }) as ComponentFlowNode;

// dropped in this order: read, filter, plot
const NODES = [node('read', 'c-read'), node('filter', 'c-filter'), node('plot', 'c-plot')];

describe('rankAgainstOrder', () => {
  it('without a selection ranks against the most recently added node first', () => {
    expect(rankAgainstOrder(NODES, null, new Set())).toEqual(['c-plot', 'c-filter', 'c-read']);
  });

  it('ranks against the selected node first - to branch off an older one', () => {
    expect(rankAgainstOrder(NODES, 'read', new Set())).toEqual(['c-read', 'c-plot', 'c-filter']);
  });

  it('counts a component on several nodes once, at its highest place', () => {
    const twice = [...NODES, node('filter-2', 'c-filter')];
    expect(rankAgainstOrder(twice, 'read', new Set())).toEqual(['c-read', 'c-filter', 'c-plot']);
  });

  it('leaves out deleted components, selected or not', () => {
    expect(rankAgainstOrder(NODES, 'read', new Set(['c-read', 'c-plot']))).toEqual(['c-filter']);
  });
});
