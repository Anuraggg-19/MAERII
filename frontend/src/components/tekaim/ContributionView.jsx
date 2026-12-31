import React from "react";
import { tekaimRequest } from "../../services/api";
import { Section } from "../common";
import { ReasonForm, Versions } from "./Corrections";
import { FormError, useSubmit } from "./fields";
import KnowledgeView, { History, StatusBadge } from "./KnowledgeView";

// What a contributor sees once their knowledge has been submitted.
export default function ContributionView({
  contribution,
  options,
  active,
  open,
  close,
}) {
  const { error, submit } = useSubmit();
  const url = "contributions/";
  const current = ["verified", "on_hold"].includes(contribution.status);
  const correcting = contribution.versions.some((v) =>
    ["draft", "submitted", "under_review"].includes(v.status),
  );
  return (
    <div className="tk-stack">
      <div>
        <button className="plain-button" onClick={close}>
          ← Back to profile
        </button>
      </div>
      <div className="tk-heading">
        <h2>{contribution.material}</h2>
        <span className="tk-badge">Version {contribution.version}</span>
        <StatusBadge status={contribution.status} />
      </div>
      {current && contribution.change_requested && (
        <p className="tk-ask-note">
          A reviewer asked for a correction. Their reason is in the history
          below.
        </p>
      )}
      <Section title="History">
        <History events={contribution.events} />
      </Section>
      <FormError>{error}</FormError>
      <Versions
        versions={contribution.versions}
        current={contribution.contribution_id}
        open={(id) =>
          submit(async () => open((await tekaimRequest(url + id)).contribution))
        }
      />
      <KnowledgeView item={contribution} stages={options.media.stages} />
      {current && correcting && (
        <p className="tk-hint">A correction of this account is in progress.</p>
      )}
      {current && active && !correcting && (
        <ReasonForm
          title="Suggest a correction"
          label="What should be corrected?"
          hint={
            contribution.status === "verified"
              ? "This opens a copy you can change. The approved version stays in use until a reviewer approves the new one."
              : "This opens a copy you can change. This account stays on hold until a reviewer decides."
          }
          action="Start correction"
          send={async (reason) =>
            open(
              (
                await tekaimRequest(
                  `${url}${contribution.contribution_id}/correction`,
                  { body: { reason } },
                )
              ).contribution,
            )
          }
        />
      )}
    </div>
  );
}
