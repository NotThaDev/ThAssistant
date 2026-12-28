import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createBrowserRouter, Navigate } from 'react-router';
import { RouterProvider } from 'react-router/dom';
import { App } from '@/App';
import './index.css';
import { BoardPage } from '@/pages/board';
import { HistoryPage } from '@/pages/history';
import { SettingsPage } from '@/pages/settings';
import { StatusPage } from '@/pages/status';
import { UsagePage } from '@/pages/usage';

const router = createBrowserRouter([
  {
    element: <App />,
    children: [
      { index: true, element: <StatusPage /> },
      { path: 'board', element: <BoardPage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: 'history', element: <HistoryPage /> },
      { path: 'usage', element: <UsagePage /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
]);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
