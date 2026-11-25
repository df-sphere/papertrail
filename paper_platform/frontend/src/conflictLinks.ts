export type ConflictLink = { paper_id: string; id: string };

export function readConflictLink(search: string): ConflictLink | null {
  const params = new URLSearchParams(search);
  if (
    !params.has("conflict") &&
    (!params.has("paper") || params.has("staging"))
  )
    return null;
  const uuid =
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  const paper = params.get("paper") || "",
    id = params.get("conflict") || "";
  if (
    !uuid.test(paper) ||
    !uuid.test(id) ||
    params.getAll("paper").length !== 1 ||
    params.getAll("conflict").length !== 1
  )
    throw new Error(
      "This conflict link is invalid. Open Conflicts to find your saved reviews.",
    );
  return { paper_id: paper, id };
}

export function conflictLocation(
  href: string,
  review: ConflictLink | null,
): string {
  const url = new URL(href);
  if (!url.searchParams.has("staging") || review)
    url.searchParams.delete("paper");
  url.searchParams.delete("conflict");
  if (review) {
    url.searchParams.delete("staging");
    url.searchParams.set("paper", review.paper_id);
    url.searchParams.set("conflict", review.id);
  }
  return url.pathname + url.search + url.hash;
}
