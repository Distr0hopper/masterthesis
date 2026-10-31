import { Link, useParams } from 'react-router-dom';
import { Building2, CalendarDays, Copy, Mail, Package, PenLine } from 'lucide-react';
import { AxiosError } from 'axios';
import { useComponents } from '@/api/components';
import { getCreatorDisplay } from '@/api/transformer';
import { useUserProfile, type UserProfileDto } from '@/api/users';
import { ComponentCard } from '@/components/component-browse/ComponentCard';
import { Pagination } from '@/components/common/Pagination';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { copyToClipboard } from '@/lib/clipboard';
import { ROUTES } from '@/lib/routes';
import { usePageParams } from '@/lib/usePageParams';
import { useAuthStore } from '@/store/auth.store';

/** "JD" for Jane Doe - else the email's first letter, for a profile without a name yet. */
function initialsOf(profile: UserProfileDto): string {
  const initials = [profile.firstName, profile.lastName].map((part) => part?.trim().charAt(0) ?? '').join('');
  return (initials || profile.email.charAt(0)).toUpperCase();
}

/** "August 2026" - how long someone has been around, the day doesn't matter. */
function formatMonthYear(date: Date): string {
  return date.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
}

/** Any user's public profile: who they are, how to contact them, and what they published. */
export default function UserProfilePage() {
  const { id = '' } = useParams<{ id: string }>();
  const { limit, offset, setOffset } = usePageParams();
  const currentUserId = useAuthStore((state) => state.user?.id);
  const { data: profile, isLoading, error } = useUserProfile(id);
  const { data: components, isLoading: componentsLoading } = useComponents({ createdBy: id, limit, offset });

  if (isLoading) return <p className="text-slate-500">Loading profile...</p>;
  if (!profile) {
    const notFound = error instanceof AxiosError && error.response?.status === 404;
    return <p className="text-slate-500">{notFound ? 'This user does not exist.' : 'Could not load this profile.'}</p>;
  }

  const name = getCreatorDisplay(profile);
  const isMe = currentUserId === profile.id;
  const items = components?.items ?? [];
  const total = components?.total ?? 0;
  const backTo = ROUTES.userProfile(profile.id);

  return (
    <div>
      <Card>
        <CardContent className="flex flex-col gap-5 p-6 md:flex-row md:items-center">
          <div
            aria-hidden
            className="flex h-16 w-16 shrink-0 items-center justify-center rounded-full bg-jmu-blue-50 text-xl font-semibold text-jmu-blue-800"
          >
            {initialsOf(profile)}
          </div>

          <div className="min-w-0 flex-1">
            <h1 className="text-2xl font-semibold break-words text-slate-900">{name}</h1>
            {profile.affiliation && (
              <p className="mt-0.5 flex items-center gap-1.5 text-base text-slate-700">
                <Building2 className="h-4 w-4 shrink-0 text-slate-400" aria-hidden />
                {profile.affiliation}
              </p>
            )}
            <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-600">
              <span className="inline-flex items-center gap-1.5">
                <CalendarDays className="h-4 w-4 shrink-0 text-slate-400" aria-hidden />
                Member since {formatMonthYear(new Date(profile.createdAt))}
              </span>
              {components && (
                <span className="inline-flex items-center gap-1.5">
                  <Package className="h-4 w-4 shrink-0 text-slate-400" aria-hidden />
                  {total} published {total === 1 ? 'component' : 'components'}
                </span>
              )}
            </p>
          </div>

          {/* the address stays visible and copyable - mailto alone does nothing without a mail app */}
          <div className="flex flex-col gap-2 md:items-end">
            {isMe ? (
              <Button asChild variant="outline">
                <Link to={ROUTES.profile}>
                  <PenLine className="h-4 w-4" />
                  Edit profile
                </Link>
              </Button>
            ) : (
              <Button asChild className="bg-jmu-blue-800 hover:bg-jmu-blue-800/90">
                <a href={`mailto:${profile.email}`}>
                  <Mail className="h-4 w-4" />
                  Contact {profile.firstName ?? name}
                </a>
              </Button>
            )}
            <div className="flex items-center gap-1 text-sm text-slate-600">
              <span className="break-all">{profile.email}</span>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7 shrink-0 text-slate-500"
                onClick={() => copyToClipboard(profile.email)}
                title="Copy email address"
                aria-label="Copy email address"
              >
                <Copy className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      <h2 className="mt-8 text-lg font-semibold text-slate-900">Published components</h2>
      {componentsLoading ? (
        <p className="mt-4 text-slate-500">Loading components...</p>
      ) : items.length === 0 ? (
        <p className="mt-4 text-slate-500">{isMe ? "You haven't" : `${name} hasn't`} published anything yet.</p>
      ) : (
        <>
          <div className="mt-4 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
            {items.map((component) => (
              <ComponentCard key={component.id} component={component} backTo={backTo} />
            ))}
          </div>
          <Pagination
            totalItems={total}
            itemsPerPage={limit}
            currentPage={Math.floor(offset / limit) + 1}
            onPageChange={(page) => setOffset((page - 1) * limit)}
          />
        </>
      )}
    </div>
  );
}
