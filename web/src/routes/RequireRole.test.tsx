import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { User } from "@/api/endpoints";
import type { AuthState } from "@/features/auth/AuthProvider";

import { RequireRole } from "./RequireRole";

const auth = vi.hoisted((): { state: AuthState } => ({ state: { status: "loading" } }));
vi.mock("@/features/auth/AuthProvider", () => ({ useAuth: () => auth }));

const user = (role: User["role"]): AuthState => ({
  status: "authenticated",
  user: { id: "u1", email: "ada@example.com", role, is_active: true, created_at: "" },
});

function renderAt(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/" element={<p>Landing</p>} />
        <Route
          path="/admin"
          element={
            <RequireRole area="admin">
              <p>Admin console</p>
            </RequireRole>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

describe("RequireRole", () => {
  it("sends anonymous visitors to sign in", () => {
    auth.state = { status: "anonymous", ended: null };
    renderAt("/admin");
    expect(screen.getByText("Landing")).toBeInTheDocument();
  });

  it("explains instead of rendering a page the role cannot use", () => {
    auth.state = user("ANALYST");
    renderAt("/admin");
    expect(screen.queryByText("Admin console")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /not available for your role/i })).toBeVisible();
    expect(screen.getByRole("link", { name: /start page/i })).toHaveAttribute("href", "/fraud");
  });

  it("renders the page for an allowed role", () => {
    auth.state = user("ADMIN");
    renderAt("/admin");
    expect(screen.getByText("Admin console")).toBeInTheDocument();
  });
});
