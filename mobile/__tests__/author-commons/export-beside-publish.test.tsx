import React from "react";
import { render, screen } from "@testing-library/react-native";

// Export (EPUB/PDF) sits beside Publish in the Library sheet, and a successful
// export tells the host to refresh status so the Publish gate updates.
const mockCheckout = jest.fn();
jest.mock("@/components/CheckoutButton", () => {
  const { Text } = jest.requireActual("react-native");
  return {
    CheckoutButton: (props: { book: { id: string }; onDone?: () => void }) => {
      mockCheckout(props);
      return <Text>checkout-{props.book.id}</Text>;
    },
  };
});

jest.mock("@/components/PublishButton", () => ({ PublishButton: () => null }));

import { BookMetadataModal } from "@/components/BookMetadataModal";

const BOOK = { id: "b1", title: "My Book", toc: { subjects: [] }, createdAt: "2026-01-01", source: "user" } as never;

describe("export buttons beside Publish", () => {
  beforeEach(() => mockCheckout.mockClear());

  it("renders CheckoutButton for an authored book with a publish id", () => {
    const onExported = jest.fn();
    render(
      <BookMetadataModal
        visible
        book={BOOK}
        meta={{ title: "My Book" }}
        publishBookId="b1"
        onExported={onExported}
        onRead={jest.fn()}
        onClose={jest.fn()}
      />,
    );
    expect(screen.getByText("checkout-b1")).toBeTruthy();
    expect(mockCheckout.mock.calls[0][0].onDone).toBe(onExported);
  });

  it("omits export buttons when there is no book loaded", () => {
    render(
      <BookMetadataModal
        visible
        book={null}
        meta={{ title: "My Book" }}
        publishBookId="b1"
        onRead={jest.fn()}
        onClose={jest.fn()}
      />,
    );
    expect(screen.queryByText(/checkout-/)).toBeNull();
  });
});
