// Mirrors the registration policy so people see problems while typing. The server stays
// the authority: it also rejects common passwords, which the browser cannot know.
export const PASSWORD_MIN = 12;
export const PASSWORD_MAX = 128;

export interface PasswordCheck {
  label: string;
  met: boolean;
}

function isSequential(value: string): boolean {
  if (value.length < 2) return false;
  const steps = new Set<number>();
  for (let index = 1; index < value.length; index += 1) {
    steps.add(value.charCodeAt(index) - value.charCodeAt(index - 1));
  }
  return steps.size === 1 && (steps.has(1) || steps.has(-1));
}

export function passwordChecks(password: string, email: string): PasswordCheck[] {
  const lowered = password.toLowerCase();
  const name = (email.split("@", 1)[0] ?? "").toLowerCase();
  return [
    {
      label: `${PASSWORD_MIN} to ${PASSWORD_MAX} characters`,
      met: password.length >= PASSWORD_MIN && password.length <= PASSWORD_MAX,
    },
    {
      label: "Not repetitive or sequential",
      met: password.length > 0 && new Set(lowered).size >= 4 && !isSequential(lowered),
    },
    {
      label: "Does not contain the name part of your email",
      met: password.length > 0 && (name.length < 3 || !lowered.includes(name)),
    },
  ];
}
