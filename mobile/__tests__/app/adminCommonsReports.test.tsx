import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react-native";

jest.mock("expo-router", () => {
  const React_ = require("react");
  const { Text } = require("react-native");
  return {
    useFocusEffect: (cb: () => void) => {
      React_.useEffect(() => cb(), []);
    },
    Redirect: ({ href }: { href: string }) => React_.createElement(Text, null, `redirect:${href}`),
  };
});

jest.mock("@/auth/AuthProvider", () => ({
  useAuth: () => ({ status: "signed_in", accessToken: "t", session: null }),
}));

let mockAccount: { is_super_admin: boolean } | null = { is_super_admin: true };
jest.mock("@/hooks/useAccount", () => ({
  useAccount: () => ({ account: mockAccount }),
}));

const mockAlertSpy = jest.fn();
jest.mock("@/lib/alert", () => ({
  Alert: { alert: (...args: unknown[]) => mockAlertSpy(...args) },
}));

jest.mock("@/api/adminClient", () => ({
  listCommonsReports: jest.fn(async () => ({
    items: [
      {
        id: "r1",
        book_id: "b1",
        title: "Algebra",
        book_status: "live",
        reason: "copyright",
        description: "my chapter, copied",
        contact_email: "rights@example.org",
        status: "open",
        created_at: "2026-11-30T00:00:00Z",
      },
      {
        id: "r2",
        book_id: "b2",
        title: "Held book",
        book_status: "flagged",
        reason: "impersonation",
        description: "pretends to be a teacher",
        contact_email: null,
        status: "open",
        created_at: "2026-11-29T00:00:00Z",
      },
    ],
    total: 2,
    page: 1,
    page_size: 50,
  })),
  triageCommonsReport: jest.fn(async () => undefined),
  restoreCommonsEntry: jest.fn(async () => undefined),
}));

import { restoreCommonsEntry, triageCommonsReport } from "@/api/adminClient";
import CommonsReportsScreen from "../../app/admin/commons-reports";

beforeEach(() => {
  mockAccount = { is_super_admin: true };
  mockAlertSpy.mockClear();
  (triageCommonsReport as jest.Mock).mockClear();
  (restoreCommonsEntry as jest.Mock).mockClear();
});

it("lists open reports with their listing state", async () => {
  render(<CommonsReportsScreen />);
  await waitFor(() => expect(screen.getByText("Algebra")).toBeTruthy());
  expect(screen.getByText("Held book")).toBeTruthy();
  expect(screen.getByText("2 open reports")).toBeTruthy();
  expect(screen.getByText(/Reporter asked for an update: rights@example.org/)).toBeTruthy();
});

it("offers Flag and Remove only on a live listing; Restore only on a flagged one", async () => {
  render(<CommonsReportsScreen />);
  await waitFor(() => expect(screen.getByText("Algebra")).toBeTruthy());
  // One live row (Flag, Remove) and one flagged row (Restore, Remove).
  expect(screen.getAllByLabelText("Flag")).toHaveLength(1);
  expect(screen.getAllByLabelText("Restore")).toHaveLength(1);
  expect(screen.getAllByLabelText("Remove")).toHaveLength(2);
});

it("dismiss runs at once, with no confirmation", async () => {
  render(<CommonsReportsScreen />);
  await waitFor(() => expect(screen.getByText("Algebra")).toBeTruthy());
  fireEvent.press(screen.getAllByLabelText("Dismiss")[0]);
  await waitFor(() => expect(triageCommonsReport).toHaveBeenCalledWith("t", "r1", "dismiss"));
  expect(mockAlertSpy).not.toHaveBeenCalled();
});

it("flag asks first, then triages", async () => {
  render(<CommonsReportsScreen />);
  await waitFor(() => expect(screen.getByText("Algebra")).toBeTruthy());
  fireEvent.press(screen.getByLabelText("Flag"));
  expect(mockAlertSpy).toHaveBeenCalledWith(
    "Flag this listing?",
    expect.any(String),
    expect.any(Array),
  );
  expect(triageCommonsReport).not.toHaveBeenCalled();
  const buttons = mockAlertSpy.mock.calls[0][2] as { text: string; onPress?: () => void }[];
  buttons.find((b) => b.text === "Flag")?.onPress?.();
  await waitFor(() => expect(triageCommonsReport).toHaveBeenCalledWith("t", "r1", "flag"));
});

it("restore asks first, then restores the listing by book id", async () => {
  render(<CommonsReportsScreen />);
  await waitFor(() => expect(screen.getByText("Held book")).toBeTruthy());
  fireEvent.press(screen.getByLabelText("Restore"));
  const buttons = mockAlertSpy.mock.calls[0][2] as { text: string; onPress?: () => void }[];
  buttons.find((b) => b.text === "Restore")?.onPress?.();
  await waitFor(() => expect(restoreCommonsEntry).toHaveBeenCalledWith("t", "b2"));
});

it("non-operators are redirected away", () => {
  mockAccount = { is_super_admin: false };
  render(<CommonsReportsScreen />);
  expect(screen.getByText("redirect:/settings")).toBeTruthy();
});
