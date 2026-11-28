import { render, fireEvent } from "@testing-library/react-native";
const mockPush = jest.fn();
jest.mock("expo-router", () => ({ useRouter: () => ({ push: mockPush }) }));
import { LandingHome } from "@/components/landing/LandingHome";

beforeEach(() => mockPush.mockClear());

test("hero shows headline, accent word, and honest subhead", () => {
  const { getByText, queryByText } = render(<LandingHome />);
  expect(getByText(/Turn expertise into/i)).toBeTruthy();
  expect(getByText(/trusted knowledge/i)).toBeTruthy();
  expect(getByText(/approve every version/i)).toBeTruthy();
  expect(getByText(/For authors, educators, and publishers/i)).toBeTruthy();
  expect(getByText("Eleven formats")).toBeTruthy();
  expect(getByText("Your sign-off on every version")).toBeTruthy();
  // honesty guardrails: no fabricated proof strings
  expect(queryByText(/review time/i)).toBeNull();
  expect(queryByText(/YouTube/i)).toBeNull();
});

test("example video replaces the approval-record card on native", () => {
  const { getByText, queryByText } = render(<LandingHome />);
  expect(getByText(/Watch the example video/i)).toBeTruthy();
  expect(queryByText(/never hide who signed off/i)).toBeNull();
});

test("Formats lists only built exports", () => {
  const { getByText, queryByText } = render(<LandingHome />);
  // exact match: step copy also mentions PDF, so chips are matched by full label
  ["EPUB", "PDF", "Carousel", "Audio"].forEach((f) => expect(getByText(f)).toBeTruthy());
  expect(queryByText(/Newsletter/i)).toBeNull();
});

test("primary CTA routes to work-with-me", () => {
  const { getByText } = render(<LandingHome />);
  fireEvent.press(getByText(/Book a 30-minute conversation/i));
  expect(mockPush).toHaveBeenCalledWith("/work-with-me");
});
