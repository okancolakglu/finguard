import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { changeRole, type Role } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { Alert } from "@/design/Alert";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Field, Select } from "@/design/Field";

import { UUID_PATTERN } from "./ids";

export function RoleChange() {
  const [userId, setUserId] = useState("");
  const [role, setRole] = useState<Role>("ANALYST");
  const mutation = useMutation({ mutationFn: () => changeRole(userId.trim(), role) });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (UUID_PATTERN.test(userId.trim())) mutation.mutate();
  }

  return (
    <Card title="Change role">
      <form className="flex flex-col gap-4" onSubmit={submit}>
        <Field
          label="User ID"
          mono
          placeholder="user UUID"
          value={userId}
          onChange={(event) => {
            setUserId(event.target.value);
          }}
          hint="The change applies on the user's next request; no new sign-in is needed."
          spellCheck={false}
        />
        <div className="flex items-end gap-2">
          <div className="flex-1">
            <Select
              label="Role"
              value={role}
              onChange={(event) => {
                setRole(event.target.value as Role);
              }}
            >
              <option value="USER">USER</option>
              <option value="ANALYST">ANALYST</option>
              <option value="ADMIN">ADMIN</option>
            </Select>
          </div>
          <Button type="submit" disabled={!UUID_PATTERN.test(userId.trim()) || mutation.isPending}>
            Apply role
          </Button>
        </div>
        {mutation.error instanceof ApiError && <ErrorAlert error={mutation.error} />}
        <div aria-live="polite">
          {mutation.data && (
            <Alert tone="ok" title="Role changed">
              {mutation.data.email} is now {mutation.data.role}.
            </Alert>
          )}
        </div>
      </form>
    </Card>
  );
}
