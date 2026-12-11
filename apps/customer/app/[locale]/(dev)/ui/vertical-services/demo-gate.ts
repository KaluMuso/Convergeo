/**
 * Dev demo for services cards. Both flags are required:
 * the UI preview gate and the vertical shell demo gate.
 */
export function verticalServicesDemoEnabled(
  env: Record<string, string | undefined> = process.env,
): boolean {
  return (
    env.NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO === "true" &&
    env.NEXT_PUBLIC_ENABLE_UI_PREVIEW === "true"
  );
}
