import React, { useState } from "react";
import { Text } from "react-native";
import { fireEvent, render, screen } from "@testing-library/react-native";
import { TopicTreeEditor } from "../../src/components/TopicTreeEditor";
import type { StructuredTOC } from "../../src/types/book";

// One-time "link sources" step: the owner ticks sources per topic, which
// writes unit.source_ids (Regenerate refuses a topic with none).
const TOC: StructuredTOC = {
  subjects: [
    {
      subject_label: "Physics",
      units: [
        { title: "Kinematics", subtopics: [], prerequisites: [], source_ids: ["i1"] },
        { title: "Dynamics", subtopics: [], prerequisites: [] },
      ],
    },
  ],
};

const OPTIONS = [
  { id: "i1", label: "S1 Notes" },
  { id: "i2", label: "S2 Transcript" },
];

function Harness({ initial }: { initial: StructuredTOC }) {
  const [toc, setToc] = useState(initial);
  return (
    <>
      <TopicTreeEditor toc={toc} onChange={setToc} sourceOptions={OPTIONS} />
      <Text testID="json">{JSON.stringify(toc)}</Text>
    </>
  );
}

const jsonOf = () => JSON.parse(screen.getByTestId("json").props.children as string) as StructuredTOC;

describe("TopicTreeEditor source picker", () => {
  it("toggles a source onto a topic and off again", () => {
    render(<Harness initial={TOC} />);
    fireEvent.press(screen.getByLabelText("Link S2 Transcript to topic 1.2"));
    expect(jsonOf().subjects[0].units[1].source_ids).toEqual(["i2"]);
    fireEvent.press(screen.getByLabelText("Link S2 Transcript to topic 1.2"));
    expect(jsonOf().subjects[0].units[1].source_ids).toEqual([]);
  });

  it("keeps existing links when adding another", () => {
    render(<Harness initial={TOC} />);
    fireEvent.press(screen.getByLabelText("Link S2 Transcript to topic 1.1"));
    expect(jsonOf().subjects[0].units[0].source_ids).toEqual(["i1", "i2"]);
  });

  it("shows 'No source linked yet' only for topics without sources", () => {
    render(<Harness initial={TOC} />);
    expect(screen.getAllByText("No source linked yet")).toHaveLength(1);
  });

  it("renders no picker when sourceOptions is omitted", () => {
    render(<TopicTreeEditor toc={TOC} onChange={() => {}} />);
    expect(screen.queryByText("Link sources:")).toBeNull();
  });
});
