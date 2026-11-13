import type { ComponentStatus, ParameterDto } from '@/api/components';

/** The newest version Save synced into My Components - the next Save works on it. */
export interface LinkedWorkflowDto {
  id: string;
  version: number;
  status: ComponentStatus;
  /** a version of its lineage is public, so the name is fixed - a renamed canvas would be refused on Save */
  nameLocked: boolean;
}

export interface WorkflowDraftListItemDto {
  id: string;
  name: string;
  nodeCount: number;
  updatedAt: string;
  linkedWorkflow: LinkedWorkflowDto | null;
}

export interface WorkflowDraftDetailDto {
  id: string;
  name: string;
  canvasState: string;
  nodeCount: number;
  updatedAt: string;
  createdAt: string;
  linkedWorkflow: LinkedWorkflowDto | null;
  /** componentIds on the canvas whose component has since been deleted */
  missingComponentIds: string[];
  /**
   * The current ports of every other component on the canvas, by componentId. A node keeps a
   * copy from when it was dropped, and a never-published workflow changes its ports in place
   * on every sync - opening a draft takes these instead (see refreshPorts).
   */
  componentParameters: Record<string, ParameterDto[]>;
}

export interface WriteWorkflowDraftDto {
  name: string;
  canvasState: string;
  nodeCount: number;
}

export interface SyncedWorkflowDto {
  workflowId: string;
  name: string;
  stepCount: number;
  version: number;
  status: ComponentStatus;
}

/** One thing wrong with a saved canvas, as the backend judges it. */
export interface CanvasProblemDto {
  /** backend-defined kind (`disconnected-node`, `incompatible-connection`, ...) */
  type: string;
  /** ready to show, names the component it is about */
  message: string;
  /** stops export and sync; otherwise a warning the user may confirm */
  blocking: boolean;
  /** stops a sync, though maybe not an export - the placeholder name may not become a lineage's */
  blocksSync: boolean;
  nodeId: string | null;
  edgeId: string | null;
}

/** What export would make of the saved canvas. */
export interface CanvasValidationDto {
  /** no blocking problem - export goes through */
  exportable: boolean;
  problems: CanvasProblemDto[];
}
