import React, { useEffect, useState } from "react";
import { tekaimRequest } from "../../services/api";
import { localFor, monthName } from "../../utils/tekaim";
import { ReportButton } from "./Feedback";

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const FIRST = 3;
const TEXT = {
  overview: ["What local people do and know", "Practices"],
  making: ["How local people prepare and use it", "Practices"],
  market: ["What local people report about prices and buyers", "Observations"],
};

function Credit({ item }) {
  return (
    <p className="tk-hint">
      {item.credit} ({item.plant_part.toLowerCase()}), recorded in{" "}
      {monthName(item.recorded)}
    </p>
  );
}

function Item({ item, mfpId, canOpen }) {
  return (
    <li className="tk-statement-item expert">
      <span className={"tk-badge" + (item.sample ? " tk-sample" : "")}>
        {item.sample ? "Made-up sample" : "From a local contributor"}
      </span>
      <p className="tk-hint">{item.label}</p>
      <blockquote className="tk-answer">{item.text}</blockquote>
      {item.per_unit && <p>That is {item.per_unit}.</p>}
      {item.missing?.length > 0 && (
        <p className="tk-hint">Not stated: {item.missing.join(", ")}.</p>
      )}
      {item.clarify && <p className="tk-hint">{item.clarify}</p>}
      <Credit item={item} />
      <div className="tk-actions">
        {canOpen && (
          <a href={"#experts/" + item.contribution_id}>
            Open the full account (version {item.version})
          </a>
        )}
        <ReportButton
          mfpId={mfpId}
          topic={item.topic}
          subject={item.label}
          target={{
            kind: "expert",
            contribution_id: item.contribution_id,
            label: item.label,
          }}
        />
      </div>
    </li>
  );
}

function Group({ group, mfpId, canOpen }) {
  const [all, setAll] = useState(false);
  const items = all ? group.items : group.items.slice(0, FIRST);
  return (
    <section>
      <h4>{group.title}</h4>
      {group.accounts > 1 && (
        <p className="tk-hint">
          From {plural(group.accounts, "account")}. People may do this
          differently, and MAERII does not rank them.
        </p>
      )}
      <ul className="tk-list">
        {items.map((item, i) => (
          <Item
            key={item.contribution_id + item.label + i}
            item={item}
            mfpId={mfpId}
            canOpen={canOpen}
          />
        ))}
      </ul>
      {group.items.length > FIRST && (
        <button className="plain-button" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${group.items.length}`}
        </button>
      )}
    </section>
  );
}

function Panel({ view, data, failed, material, retry }) {
  const [title, noun] = TEXT[view];
  const body = () => {
    if (failed)
      return (
        <div role="status">
          <p>
            Local knowledge could not be loaded just now. The rest of this page
            is not affected.
          </p>
          <button className="plain-button" onClick={retry}>
            Try again
          </button>
        </div>
      );
    if (!data) return <p className="tk-hint">Looking for local knowledge…</p>;
    if (!data.groups.length)
      return (
        <p className="tk-hint">
          No verified local account covers this for {material.name} yet.
        </p>
      );
    return (
      <div className="tk-stack">
        <p className="tk-ask-note">
          {noun} in the contributors’ own words, checked by a reviewer. They are
          personal experience, not the practice of every community
          {view === "making" &&
            ", and are separate from the AI-written suggestions below"}
          .
        </p>
        {data.sample_accounts > 0 && (
          <p className="tk-ask-note tk-sample">
            This includes{" "}
            {plural(data.sample_accounts, "made-up sample account")} for
            demonstration. Do not rely on them.
          </p>
        )}
        {view === "market" && (
          <div className="tk-ask-note">
            <strong>These are different kinds of price:</strong>
            <ul className="tk-statement">
              <li>
                Prices here are what contributors say they received or paid.
              </li>
              {!!material.msp && (
                <li>
                  The government support price (MSP) in MAERII is ₹
                  {material.msp} per {material.unit || "kg"}.
                </li>
              )}
              <li>
                Online prices below are what shops ask, often for packaged
                products.
              </li>
            </ul>
            <p>
              The difference between them is not a profit, and local reports do
              not change the demand score.
            </p>
          </div>
        )}
        {data.findings.length > 0 && (
          <section>
            <h4>What the local prices show together</h4>
            <ul className="tk-statement">
              {data.findings.map((f) => (
                <li key={f.text}>
                  {f.sample && "Made-up sample: "}
                  {f.text}
                </li>
              ))}
            </ul>
          </section>
        )}
        {data.groups.map((group) => (
          <Group
            key={group.id}
            group={group}
            mfpId={data.mfp_id}
            canOpen={data.can_open}
          />
        ))}
        {data.gaps.length > 0 && (
          <p className="tk-hint">
            No verified local account yet about: {data.gaps.join(", ")}.
          </p>
        )}
      </div>
    );
  };
  return (
    <section className="section-card tk-card tk-local">
      <h3>{title}</h3>
      {body()}
    </section>
  );
}

// Read again whenever the page is shown, so withdrawn knowledge does not linger.
// `children` receives what was found, to place it next to MAERII's own results.
export default function LocalKnowledge({
  view,
  active,
  enabled,
  material,
  children,
}) {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const mfpId = material.mfp_id;
  useEffect(() => {
    if (!enabled || !active) return undefined;
    let latest = 0;
    const load = async () => {
      const mine = ++latest;
      let result = null;
      try {
        result = await tekaimRequest(`evidence/${mfpId}?view=${view}`);
      } catch {
        // Knowledge that may have been withdrawn meanwhile is not kept on screen.
      }
      if (mine !== latest) return;
      setData(result);
      setFailed(!result);
    };
    load();
    window.addEventListener("focus", load);
    return () => {
      latest = -1;
      window.removeEventListener("focus", load);
    };
  }, [enabled, active, view, mfpId, attempt]);
  if (!enabled) return children?.([]) ?? null;
  const items = (data?.groups || []).flatMap((g) => g.items);
  return (
    <>
      <Panel
        view={view}
        data={data}
        failed={failed}
        material={material}
        retry={() => setAttempt(attempt + 1)}
      />
      {children?.(items)}
    </>
  );
}

// Inside a product card: what local people say about making this product.
export function LocalMethods({ product, items, material }) {
  const found = localFor(product, items, material);
  if (!found.length) return null;
  return (
    <div className="tk-group">
      <h4 className="process-section-title">
        How a local contributor makes this
      </h4>
      {found.map((item, i) => (
        <div className="tk-statement-item expert" key={i}>
          {item.sample && (
            <span className="tk-badge tk-sample">Made-up sample</span>
          )}
          <blockquote className="tk-answer">{item.text}</blockquote>
          <Credit item={item} />
        </div>
      ))}
      <p className="tk-hint">
        One person’s way. The recipe above was written by AI and may differ.
      </p>
    </div>
  );
}
