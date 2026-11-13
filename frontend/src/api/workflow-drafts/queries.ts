import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuthStore } from '@/store/auth.store';
import { componentKeys } from '@/api/components/queries';
import { compatibilityKeys } from '@/api/compatibility/queries';
import { workflowDraftsService } from './service';
import type { WorkflowDraftDetailDto, WriteWorkflowDraftDto } from './types';

export const draftKeys = {
  all: ['workflow-drafts'] as const,
  lists: () => [...draftKeys.all, 'list'] as const,
  detail: (id: string) => [...draftKeys.all, 'detail', id] as const,
};

export const useWorkflowDrafts = () => {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated());

  return useQuery({
    queryKey: draftKeys.lists(),
    queryFn: () => workflowDraftsService.getAll(),
    enabled: isAuthenticated,
  });
};

export const useWorkflowDraft = (id: string, enabled = true) => {
  return useQuery({
    queryKey: draftKeys.detail(id),
    queryFn: () => workflowDraftsService.getById(id),
    enabled: enabled && !!id,
    staleTime: Infinity,
    refetchOnMount: 'always',
  });
};

export const useCreateDraft = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (dto: WriteWorkflowDraftDto) => workflowDraftsService.create(dto),
    onSuccess: (created) => {
      queryClient.setQueryData(draftKeys.detail(created.id), created);
      queryClient.invalidateQueries({ queryKey: draftKeys.lists() });
    },
  });
};

export const useUpdateDraft = (id: string) => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (dto: WriteWorkflowDraftDto) => workflowDraftsService.update(id, dto),
    onSuccess: (updated) => {
      queryClient.setQueryData(draftKeys.detail(id), updated);
      queryClient.invalidateQueries({ queryKey: draftKeys.lists() });
    },
  });
};

// a mutation, not a query: it judges the canvas as just saved, so nothing is worth caching
export const useValidateDraft = () => {
  return useMutation({
    mutationFn: (id: string) => workflowDraftsService.validate(id),
  });
};

export const useExportDraft = () => {
  return useMutation({
    mutationFn: (id: string) => workflowDraftsService.exportZip(id),
  });
};

export const useExportDraftInputs = () => {
  return useMutation({
    mutationFn: (id: string) => workflowDraftsService.exportInputs(id),
  });
};

export const useSyncDraftToMyComponents = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (id: string) => workflowDraftsService.syncToMyComponents(id),
    onSuccess: (synced, id) => {
      // the first sync creates the link back to My Components, a sync after publishing moves
      // it to the new version - the cached draft (staleTime: Infinity) would miss both
      queryClient.setQueryData<WorkflowDraftDetailDto>(draftKeys.detail(id), (draft) =>
        draft
          ? {
              ...draft,
              linkedWorkflow: {
                id: synced.workflowId,
                version: synced.version,
                status: synced.status,
                // a sync never makes a version public - the lock stays what it was
                nameLocked: draft.linkedWorkflow?.nameLocked ?? false,
              },
            }
          : draft,
      );
      queryClient.invalidateQueries({ queryKey: draftKeys.lists() });
      queryClient.invalidateQueries({ queryKey: componentKeys.all });
      // a never-published workflow changes its ports in place - a verdict about one of its
      // ports may be stale now. Removed, not invalidated: the canvas reads cached verdicts
      // directly, and a stale-marked one would still be read
      queryClient.removeQueries({ queryKey: compatibilityKeys.all });
    },
  });
};

export const useDeleteDraft = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, deleteLinkedWorkflow = false }: { id: string; deleteLinkedWorkflow?: boolean }) =>
      workflowDraftsService.delete(id, deleteLinkedWorkflow),
    onSuccess: (_result, { id, deleteLinkedWorkflow }) => {
      queryClient.removeQueries({ queryKey: draftKeys.detail(id) });
      queryClient.invalidateQueries({ queryKey: draftKeys.lists() });
      if (deleteLinkedWorkflow) {
        queryClient.invalidateQueries({ queryKey: componentKeys.all });
      }
    },
  });
};
