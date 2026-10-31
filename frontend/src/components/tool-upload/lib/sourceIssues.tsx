import type { ReactNode } from 'react';
import { ComponentLink } from '@/components/common/ComponentLink';
import { UserContact } from '@/components/common/UserLink';
import { ComponentStatus } from '@/api/components';
import { hiddenRepoOwnerOf, type PackagePreviewDto } from '@/api/tools';
import { getErrorMessage } from '@/lib/errors';

/** Why a fetched repo can't be packaged at all - shown on the source step, blocks continuing. */
export function sourceIssuesOf(preview: PackagePreviewDto | undefined): ReactNode[] {
  const existing = preview?.existing;
  if (!preview || !existing) return [];
  // the tool the repo is already packaged as - where to go instead
  const existingLink = (
    <ComponentLink
      componentId={existing.id}
      kind={existing.kind}
      name={existing.name}
      version={existing.version}
      className="inline-flex"
    />
  );
  if (preview.alreadyPackaged) {
    return [
      <>
        Already up to date - commit <code className="text-xs">{preview.commitSha.slice(0, 7)}</code> is already packaged
        as {existingLink}
        {existing.status === ComponentStatus.DRAFT ? ', which is still a draft - publish it from its page.' : '.'}
      </>,
    ];
  }
  if (!existing.canAddVersion) {
    return [
      <>
        This repository is already packaged as {existingLink}, and only its owner can add new versions.
        {existing.createdBy && (
          <>
            {' '}
            To get the new commit packaged, contact <UserContact user={existing.createdBy} />.
          </>
        )}
      </>,
    ];
  }
  return [];
}

/**
 * Why a repo couldn't be read at all. A repo already packaged as someone else's draft is
 * refused without showing the tool - but with its owner, whom to ask to publish it.
 */
export function readErrorOf(error: unknown): ReactNode {
  const owner = hiddenRepoOwnerOf(error);
  if (owner) {
    return (
      <>
        This repository is already packaged by <UserContact user={owner} />, who hasn&apos;t published it yet. Contact
        them to have it published, instead of packaging it a second time.
      </>
    );
  }
  return getErrorMessage(error, 'Could not package this repository.');
}
