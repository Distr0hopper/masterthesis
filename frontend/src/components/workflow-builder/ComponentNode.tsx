import { Handle, Position, useReactFlow, type NodeProps } from '@xyflow/react';
import { AlertTriangle, ExternalLink, Info, PenLine, Trash2, Workflow } from 'lucide-react';
import {
  ComponentKind,
  UNRESOLVED_FORMAT_HINT,
  isManualFormatLabel,
  isUnresolvedFormatLabel,
  type ParameterDisplayModel,
} from '@/api/components';
import { configParameters, dataInputs, dataOutputs } from './lib/portKinds';
import { formatPortType } from './lib/ports';
import { componentDetailRoute } from '@/lib/routes';
import type { ComponentFlowNode } from './types';
import { DomainBadges } from '@/components/common/DomainBadges';

// Handles are absolutely positioned against their containing block's padding box, so each
// one lands on the card's edge as long as its row spans the full card width - horizontal
// padding inside the row does not push it in. The card therefore cannot use
// `overflow-hidden` (it would clip handles straddling the border); the header rounds its
// own top corners instead.
//
// Hover feedback is a box-shadow halo, deliberately not a scale/transform: React Flow
// centres each handle with `transform: translate(-50%, -50%)`, and Tailwind's transform
// utilities emit `!important`, which would clobber that and make the dot jump on hover.
const HANDLE_BASE =
  '!h-3 !w-3 !rounded-full !border-2 !border-white !transition-shadow hover:!shadow-[0_0_0_4px_rgba(9,61,121,0.2)]';

interface PortRowProps {
  parameter: ParameterDisplayModel;
  side: 'input' | 'output';
}

function PortRow({ parameter, side }: PortRowProps) {
  const isInput = side === 'input';

  return (
    // `relative` + full width: the handle anchors to this row, landing on the card edge
    // at the row's vertical centre
    <div className={`relative px-3 py-1 ${isInput ? 'text-left' : 'text-right'}`}>
      <Handle
        type={isInput ? 'target' : 'source'}
        position={isInput ? Position.Left : Position.Right}
        // handle id === parameter name: this is what makes an edge name its real ports
        id={parameter.name}
        className={`${HANDLE_BASE} ${isInput ? '!bg-slate-400' : '!bg-jmu-blue-800'}`}
        title={parameter.description ?? parameter.name}
      />
      <div className="truncate font-mono text-xs font-semibold text-slate-900">{parameter.name}</div>
      <div
        className={`flex items-center gap-1 text-[11px] text-slate-400 ${isInput ? 'justify-start' : 'justify-end'}`}
      >
        <span className="truncate">{formatPortType(parameter)}</span>
        {isManualFormatLabel(parameter) && (
          <PenLine size={10} className="shrink-0 text-amber-500" aria-label="Format label entered by hand">
            <title>Format label entered by hand - not verified</title>
          </PenLine>
        )}
        {isUnresolvedFormatLabel(parameter) && (
          <Info size={10} className="shrink-0 text-slate-400" aria-label="Format name unavailable">
            <title>{UNRESOLVED_FORMAT_HINT}</title>
          </Info>
        )}
      </div>
    </div>
  );
}

export function ComponentNode({ id, data, selected }: NodeProps<ComponentFlowNode>) {
  // safe to call per node - useDomains() has a 1h staleTime, so every node reads the
  // same cached entry rather than triggering a request of its own
  const { deleteElements } = useReactFlow();

  const inputs = dataInputs(data.parameters);
  const outputs = dataOutputs(data.parameters);
  const configs = configParameters(data.parameters);
  const setCount = configs.filter((p) => data.parameterValues[p.name] !== undefined).length;

  const borderClass = data.missing
    ? `border-destructive ${selected ? 'shadow-md' : ''}`
    : selected
      ? 'border-jmu-blue-800 shadow-md'
      : 'border-slate-200';

  return (
    <div className={`relative min-w-[260px] rounded-lg border bg-white shadow-sm transition-shadow ${borderClass}`}>
      <div
        className={`flex items-center justify-between gap-2 rounded-t-lg py-2 pl-3 pr-2 ${
          data.missing ? 'bg-destructive' : 'bg-jmu-blue-800'
        }`}
      >
        <span className="flex items-center gap-1.5 break-all font-mono text-sm font-semibold text-white">
          {data.kind === ComponentKind.WORKFLOW && (
            <Workflow size={14} className="shrink-0 text-white/70" aria-label="Nested workflow">
              <title>Nested workflow</title>
            </Workflow>
          )}
          {data.label}
          {data.version !== undefined && (
            <span className="shrink-0 font-normal text-white/70" title={`Version ${data.version}`}>
              v{data.version}
            </span>
          )}
        </span>
        <div className="flex shrink-0 items-center">
          {/* a deleted component has no detail page left to open */}
          {!data.missing && (
            <a
              href={componentDetailRoute(data.kind, data.componentId)}
              target="_blank"
              rel="noreferrer"
              // `nodrag` keeps React Flow from starting a node drag on mousedown, which
              // would otherwise swallow the click; draggable={false} stops the browser's
              // own link drag; stopPropagation keeps the click from selecting the node
              draggable={false}
              className="nodrag rounded p-1 text-white/60 transition-colors hover:bg-white/20 hover:text-white"
              aria-label={`Open ${data.label} details in a new tab`}
              title="Open details in a new tab"
              onClick={(e) => e.stopPropagation()}
            >
              <ExternalLink size={14} />
            </a>
          )}
          <button
            type="button"
            className="nodrag rounded p-1 text-white/60 transition-colors hover:bg-white/20 hover:text-white"
            aria-label={`Remove ${data.label}`}
            title="Remove from canvas"
            onClick={() => deleteElements({ nodes: [{ id }] })}
          >
            <Trash2 size={14} />
          </button>
        </div>
      </div>

      {data.missing && (
        <div
          role="alert"
          className="flex items-start gap-1.5 border-b border-destructive/20 bg-destructive/10 px-3 py-1.5 text-xs text-destructive"
        >
          <AlertTriangle size={12} className="mt-0.5 shrink-0" aria-hidden />
          <span>Component removed from the repository. Remove this node or replace it.</span>
        </div>
      )}

      <div className="px-3 py-2">
        <DomainBadges domains={data.domains} />
      </div>

      {inputs.length > 0 && (
        <div className="border-t border-slate-100 py-1">
          {inputs.map((parameter) => (
            <PortRow key={parameter.id} parameter={parameter} side="input" />
          ))}
        </div>
      )}

      {outputs.length > 0 && (
        <div className="border-t border-slate-100 py-1">
          {outputs.map((parameter) => (
            <PortRow key={parameter.id} parameter={parameter} side="output" />
          ))}
        </div>
      )}

      {configs.length > 0 && (
        <div className="rounded-b-lg border-t border-slate-100 px-3 py-1.5 text-[11px] text-slate-400">
          {setCount} of {configs.length} parameter{configs.length === 1 ? '' : 's'} set
        </div>
      )}
    </div>
  );
}
