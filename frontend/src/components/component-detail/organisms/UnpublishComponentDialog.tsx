import { AlertTriangle } from 'lucide-react';
import { toast } from 'sonner';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog.tsx';
import { Button } from '@/components/ui/button.tsx';
import { PublicAncestors } from '@/components/common/PublicAncestors';
import {
  isRetractBlocked,
  ownPublishedAncestors,
  useComponentImpact,
  useUnpublishComponent,
  type ComponentDetailDisplayModel,
  type ComponentImpactDto,
} from '@/api/components';
import { canDeprecate, getLink } from '@/api/permissions';
import { getErrorMessage } from '@/lib/errors';

interface UnpublishComponentDialogProps {
  model: ComponentDetailDisplayModel;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** opens the deprecate dialog - offered when unpublishing is blocked */
  onDeprecateInstead: () => void;
}

function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`;
}

/**
 * Where other users still use this version privately - the same two counts the delete
 * dialog shows. Unpublishing is allowed regardless (a private draft breaks nothing public,
 * and the unpublish window exists for exactly this), but they lose it, so it is said. The
 * user's own workflows and drafts keep working: the version stays visible to its creator.
 */
function OthersUsageWarning({ impact }: { impact: ComponentImpactDto }) {
  if (impact.hiddenWorkflowCount === 0 && impact.otherDraftCount === 0) return null;

  return (
    <div role="alert" className="space-y-2 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
      <div className="flex items-start gap-2 font-medium">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden />
        <span>Other users still use this version.</span>
      </div>
      <ul className="list-disc space-y-0.5 pl-5">
        {impact.hiddenWorkflowCount > 0 && (
          <li>
            {plural(impact.hiddenWorkflowCount, 'private workflow')} of other users. They can no longer see this
            version, and cannot publish their workflow until the step runs another one.
          </li>
        )}
        {impact.otherDraftCount > 0 && (
          <li>
            On the canvas of {plural(impact.otherDraftCount, 'builder draft')} of other users. It will be flagged there
            as removed and has to be replaced before the draft can be exported.
          </li>
        )}
      </ul>
    </div>
  );
}

/**
 * Unpublishing shows its consequences before the click: the public workflows running this
 * version, at any depth. Other users' ones block it - it would break their workflow - and
 * the user's own become drafts along with it. The server enforces the same rule; its 409
 * only shows up if a parent was published between opening this dialog and confirming.
 * Other users' private workflows and builder drafts don't block it, but are named (OthersUsageWarning).
 */
export function UnpublishComponentDialog({
  model,
  open,
  onOpenChange,
  onDeprecateInstead,
}: UnpublishComponentDialogProps) {
  const { mutate: unpublish, isPending } = useUnpublishComponent();
  const { data: impact, isLoading } = useComponentImpact(getLink(model._links, 'impact'), open);

  const blocked = isRetractBlocked(impact);
  const ownCount = impact ? ownPublishedAncestors(impact).length : 0;

  const handleConfirm = () => {
    unpublish(
      { link: getLink(model._links, 'unpublish')!, unpublishParents: ownCount > 0 },
      {
        onSuccess: () => {
          onOpenChange(false);
          toast.success(
            ownCount > 0
              ? `${model.kindDisplay} unpublished, along with ${ownCount} of your workflows`
              : `${model.kindDisplay} unpublished`,
          );
        },
        onError: (error) => toast.error(getErrorMessage(error)),
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{blocked ? `${model.name} cannot be unpublished` : `Unpublish ${model.name}?`}</DialogTitle>
          <DialogDescription>
            {blocked ? 'Public workflows that run this version would break.' : 'Only you will be able to see it.'}
          </DialogDescription>
        </DialogHeader>

        {isLoading && <p className="text-sm text-slate-500">Checking where this version is used...</p>}
        {impact && <PublicAncestors impact={impact} verb="Unpublishing" />}
        {impact && !blocked && <OthersUsageWarning impact={impact} />}

        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={isPending}>
            {blocked ? 'Close' : 'Cancel'}
          </Button>
          {blocked && canDeprecate(model._links) && (
            <Button
              type="button"
              onClick={() => {
                onOpenChange(false);
                onDeprecateInstead();
              }}
            >
              Deprecate instead
            </Button>
          )}
          {!blocked && (
            <Button type="button" onClick={handleConfirm} disabled={isPending || isLoading}>
              {isPending ? 'Unpublishing...' : ownCount > 0 ? `Unpublish all ${ownCount + 1}` : 'Unpublish'}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
