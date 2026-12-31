import React from "react";
import { Section } from "../common";
import KnowledgeView, { History, StatusBadge } from "./KnowledgeView";

// What a contributor sees once their knowledge has been submitted.
export default function ContributionView({ contribution, options, close }) {
  return (
    <div className="tk-stack">
      <div>
        <button className="plain-button" onClick={close}>
          ← Back to profile
        </button>
      </div>
      <div className="tk-heading">
        <h2>{contribution.material}</h2>
        <StatusBadge status={contribution.status} />
      </div>
      <Section title="History">
        <History events={contribution.events} />
      </Section>
      <KnowledgeView item={contribution} stages={options.media.stages} />
    </div>
  );
}
