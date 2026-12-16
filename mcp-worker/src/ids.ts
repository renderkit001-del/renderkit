/**
 * The render id names the release tag and the gallery entry, while the engine
 * reads the gallery id from the spec itself. Keep the two equal so a render can
 * never land in another video's gallery slot.
 */
export function withRenderId(
  project: Record<string, unknown>,
  renderId?: string,
): Record<string, unknown> {
  if (!renderId) return project;
  const id = renderId.toLowerCase();
  if (String(project.id ?? "").toLowerCase() === id) return project;
  return { ...project, id };
}
