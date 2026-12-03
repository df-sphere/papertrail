export function paperPdfName(
  number: number | undefined,
  title: string,
): string {
  const slug = title
    .normalize("NFKD")
    .replace(/[^\x00-\x7f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64)
    .replace(/-+$/g, "");
  return `paper${number ? `_${number}` : ""}${slug ? `_${slug}` : ""}.pdf`;
}

export function pdfDownloadUrl(url: string, name?: string): string {
  if (!url.startsWith("/api/papers/")) return url;
  const parsed = new URL(url, "http://papertrail.invalid");
  parsed.searchParams.set("download", "1");
  if (name) parsed.searchParams.set("name", name);
  return parsed.pathname + parsed.search + parsed.hash;
}
