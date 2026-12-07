// F4: a trust-project book must reach the server with its project id (query
// param) so the approval gate can enforce sign-off, and the id must never leak
// into the book payload itself.
import { exportBook, publishBook } from "../../src/api/client";
import type { Book } from "../../src/types/book";

global.fetch = jest.fn();
const mockFetch = global.fetch as jest.Mock;

const base: Book = {
  id: "b1",
  title: "T",
  toc: { subjects: [] } as unknown as Book["toc"],
  createdAt: "2026-01-01T00:00:00Z",
  updatedAt: "2026-01-01T00:00:00Z",
};

// Submit returns a job id; every poll reports failure so the call returns fast.
function failingJobFetch() {
  mockFetch.mockReset();
  mockFetch
    .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ job_id: "j1" }), text: async () => "" })
    .mockResolvedValue({ ok: true, status: 200, json: async () => ({ status: "failed", error: "stop" }), text: async () => "" });
}

beforeEach(() => {
  jest.clearAllMocks();
  failingJobFetch();
});

test("publishBook sends project_id and strips trustProjectId from the body", async () => {
  await publishBook({ ...base, trustProjectId: "proj-9" }, "epub", "tok").catch(() => undefined);
  const [url, init] = mockFetch.mock.calls[0];
  expect(url).toContain("/library/b1/publish?");
  expect(url).toContain("project_id=proj-9");
  const body = JSON.parse(init.body as string);
  expect(body).not.toHaveProperty("trustProjectId");
});

test("publishBook without trustProjectId sends no project_id", async () => {
  await publishBook(base, "pdf", "tok").catch(() => undefined);
  const [url] = mockFetch.mock.calls[0];
  expect(url).not.toContain("project_id");
});

test("exportBook submit sends project_id for trust books", async () => {
  await expect(exportBook({ ...base, trustProjectId: "proj-9" }, { format: "epub" })).rejects.toThrow();
  const [url, init] = mockFetch.mock.calls[0];
  expect(url).toContain("/export/jobs?");
  expect(url).toContain("project_id=proj-9");
  expect(JSON.parse(init.body as string)).not.toHaveProperty("trustProjectId");
});

test("exportBook submit sends the Bearer token for trust books", async () => {
  await expect(
    exportBook({ ...base, trustProjectId: "proj-9" }, { format: "epub", token: "tok-1" }),
  ).rejects.toThrow();
  const [, init] = mockFetch.mock.calls[0];
  expect(init.headers).toMatchObject({ Authorization: "Bearer tok-1" });
});

test("exportBook submit without a token sends no Authorization header", async () => {
  await expect(exportBook({ ...base, trustProjectId: "proj-9" }, { format: "epub" })).rejects.toThrow();
  const [, init] = mockFetch.mock.calls[0];
  expect(init.headers).not.toHaveProperty("Authorization");
});
