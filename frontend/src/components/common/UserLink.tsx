import { ExternalLink, Mail } from 'lucide-react';
import { Link } from 'react-router-dom';
import { getCreatorDisplay, type Creator } from '@/api/transformer';
import { ROUTES } from '@/lib/routes';
import { cn } from '@/lib/utils';

interface UserLinkProps {
  userId: string;
  /** what the link reads - the user's name, or whatever stands for them (e.g. an author name) */
  children: string;
  /** open in a new tab - for pages whose state a navigation would lose, like an upload wizard */
  newTab?: boolean;
  title?: string;
  className?: string;
}

/** A user, linking to their profile - where to see who they are and how to contact them. */
export function UserLink({ userId, children, newTab = false, title, className }: UserLinkProps) {
  const classes = cn('inline-flex items-baseline text-jmu-blue-800 hover:underline', className);
  if (newTab) {
    return (
      <a
        href={ROUTES.userProfile(userId)}
        target="_blank"
        rel="noreferrer"
        title={title ?? 'Open profile in a new tab'}
        className={classes}
      >
        {children}
        <ExternalLink className="ml-1 h-3.5 w-3.5 self-center text-slate-400" aria-hidden />
      </a>
    );
  }
  return (
    <Link to={ROUTES.userProfile(userId)} title={title ?? 'View profile'} className={classes}>
      {children}
    </Link>
  );
}

/** A mailto link to a user - the one way to contact them. */
export function ContactLink({ user, className }: { user: Creator; className?: string }) {
  return (
    <a
      href={`mailto:${user.email}`}
      title={`Email ${getCreatorDisplay(user)}`}
      className={cn('inline-flex items-center gap-1 text-jmu-blue-800 hover:underline', className)}
    >
      <Mail className="h-3.5 w-3.5" aria-hidden />
      {user.email}
    </a>
  );
}

/**
 * A user's name linking to their profile, then their email - whom to ask about something
 * you can't do yourself. Opens the profile in a new tab, so it can sit inside a wizard.
 */
export function UserContact({ user }: { user: Creator & { id: string } }) {
  return (
    <>
      <UserLink userId={user.id} newTab>
        {getCreatorDisplay(user)}
      </UserLink>{' '}
      (<ContactLink user={user} />)
    </>
  );
}
