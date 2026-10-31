import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Outlet, Route, RouterProvider, createBrowserRouter, createRoutesFromElements } from 'react-router-dom';
import Header from '@/components/layout/Header';
import { ContainerLayout } from '@/components/layout/ContainerLayout';
import { FullBleedLayout } from '@/components/layout/FullBleedLayout';
import ComponentsPage from '@/pages/ComponentsPage';
import ComponentDetailPage from '@/pages/ComponentDetailPage';
import ToolUploadPage from '@/pages/ToolUploadPage';
import ToolNewVersionPage from '@/pages/ToolNewVersionPage';
import MyComponentsPage from '@/pages/MyComponentsPage';
import WorkflowUploadPage from '@/pages/WorkflowUploadPage';
import WorkflowNewVersionPage from '@/pages/WorkflowNewVersionPage';
import LoginPage from '@/pages/LoginPage';
import HomePage from '@/pages/HomePage.tsx';
import AboutPage from '@/pages/AboutPage.tsx';
import WorkflowBuilderPage from '@/pages/WorkflowBuilderPage.tsx';
import WorkflowBuilderOverviewPage from '@/pages/WorkflowBuilderOverviewPage.tsx';
import ProfilePage from '@/pages/ProfilePage.tsx';
import UserProfilePage from '@/pages/UserProfilePage.tsx';
import ProtectedRoute from '@/pages/ProtectedRoutes.tsx';
import { Toaster } from '@/components/ui/sonner.tsx';
import { SessionKeeper } from '@/api/auth/SessionKeeper';
import { ROUTES } from '@/lib/routes';

const queryClient = new QueryClient();

/** What every page shares - rendered by the router, so all of it can use router hooks. */
function AppShell() {
  return (
    <>
      <Toaster />
      <SessionKeeper />
      <Header />
      <Outlet />
    </>
  );
}

// a data router rather than <BrowserRouter>: only it can hold a navigation back (useBlocker),
// which the builder needs to ask before unsaved changes are lost
const router = createBrowserRouter(
  createRoutesFromElements(
    <Route element={<AppShell />}>
      {/* Layout routes rather than one hardcoded <main>: the builder needs the full
          viewport, every other page keeps the centred max-w-6xl container. */}
      <Route element={<ContainerLayout />}>
        <Route path={ROUTES.home} element={<HomePage />} />
        <Route path={ROUTES.about} element={<AboutPage />} />
        <Route
          path={ROUTES.profile}
          element={
            <ProtectedRoute>
              {' '}
              <ProfilePage />{' '}
            </ProtectedRoute>
          }
        />

        <Route path={ROUTES.userProfile(':id')} element={<UserProfilePage />} />

        {/* one browse list and one My Components list for both kinds; the other pages are parameterised by kind */}
        <Route path={ROUTES.browse} element={<ComponentsPage />} />
        <Route
          path={ROUTES.toolUpload}
          element={
            <ProtectedRoute>
              {' '}
              <ToolUploadPage />{' '}
            </ProtectedRoute>
          }
        />
        <Route path={ROUTES.toolDetail(':id')} element={<ComponentDetailPage key="tool" kind="tool" />} />
        <Route
          path={ROUTES.toolNewVersion(':id')}
          element={
            <ProtectedRoute>
              {' '}
              <ToolNewVersionPage />{' '}
            </ProtectedRoute>
          }
        />
        <Route
          path={ROUTES.workflowUpload}
          element={
            <ProtectedRoute>
              {' '}
              <WorkflowUploadPage />{' '}
            </ProtectedRoute>
          }
        />
        <Route path={ROUTES.workflowDetail(':id')} element={<ComponentDetailPage key="workflow" kind="workflow" />} />
        <Route
          path={ROUTES.workflowNewVersion(':id')}
          element={
            <ProtectedRoute>
              {' '}
              <WorkflowNewVersionPage />{' '}
            </ProtectedRoute>
          }
        />
        <Route
          path={ROUTES.myComponents}
          element={
            <ProtectedRoute>
              {' '}
              <MyComponentsPage />{' '}
            </ProtectedRoute>
          }
        />

        <Route path={ROUTES.login} element={<LoginPage />} />
        <Route path={ROUTES.builder} element={<WorkflowBuilderOverviewPage />} />
      </Route>

      <Route element={<FullBleedLayout />}>
        {/* the literal route must precede the dynamic one */}
        <Route path={ROUTES.builderNew} element={<WorkflowBuilderPage />} />
        <Route path={ROUTES.builderWorkflow(':id')} element={<WorkflowBuilderPage />} />
      </Route>
    </Route>,
  ),
);

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
