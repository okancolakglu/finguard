import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter } from "react-router-dom";

import { ApiError } from "./api/errors";
import { ToastProvider } from "./design/Toast";
import { AuthProvider } from "./features/auth/AuthProvider";
import { DemoPanel } from "./features/demo/DemoPanel";
import { DEMO_TOOLS } from "./features/demo/demoStore";
import { AppRoutes } from "./routes/AppRoutes";
import { DemoNotice } from "./routes/DemoNotice";

function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        // Client errors will not change on retry; rate limits and outages are shown instead.
        retry: (failures, error) =>
          failures < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      },
      mutations: { retry: false },
    },
  });
}

export function App() {
  const [queryClient] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <ToastProvider>
          <AuthProvider>
            <DemoNotice />
            {/* Room below the content so the floating demo button never covers it. */}
            <div className={DEMO_TOOLS ? "pb-16" : undefined}>
              <AppRoutes />
            </div>
            {DEMO_TOOLS && <DemoPanel />}
          </AuthProvider>
        </ToastProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
