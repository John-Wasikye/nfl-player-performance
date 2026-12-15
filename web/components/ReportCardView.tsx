"use client";

import { useJson } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatPercent } from "@/lib/format";
import type { AccuracyFile, GradedWeek, LedgerEntry, LedgerFile } from "@/lib/types";
import { AccuracyHistoryChart, withinSeries } from "./charts";
import { useMeta } from "./MetaContext";
import { Badge, Card, EmptyState, ErrorState, PageHeader, SectionTitle, Skeleton } from "./ui";

function bestBaseline(week: GradedWeek): { name: string; mae: number } | null {
  const entries = Object.entries(week.baseline_mae);
  if (entries.length === 0) return null;
  const [name, mae] = entries.reduce((a, b) => (b[1] < a[1] ? b : a));
  return { name: name.replace(/_/g, " "), mae };
}

function Margin({ week }: { week: GradedWeek }) {
  const baseline = bestBaseline(week);
  if (!baseline) return <span className="text-muted">—</span>;
  const margin = baseline.mae - week.mae;
  // Under 0.15 ahead counts as too close to call, so it isn't coloured as a win.
  const tone = margin >= 0.15 ? "up" : margin <= -0.05 ? "down" : "neutral";
  return (
    <span
      className={cn(
        "tnum font-medium",
        tone === "up" && "text-up",
        tone === "down" && "text-down",
        tone === "neutral" && "text-muted",
      )}
    >
      {margin >= 0 ? "+" : ""}
      {margin.toFixed(3)}
    </span>
  );
}

function WeeklyTable({ weeks }: { weeks: GradedWeek[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">
          Accuracy by week: the share of projections within 5 points of the real score, and mean
          absolute error against the best simple baseline, with the number of player-games each
          figure is based on.
        </caption>
        <thead>
          <tr className="border-b border-line text-left text-xs text-muted">
            <th scope="col" className="px-4 py-2 font-medium">Week</th>
            <th scope="col" className="px-4 py-2 font-medium">Players</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Within 5 pts</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Avg error</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Best baseline</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Margin</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Range hit</th>
          </tr>
        </thead>
        <tbody>
          {weeks.map((week) => {
            const baseline = bestBaseline(week);
            return (
              <tr key={week.week} className="border-b border-line last:border-b-0">
                <th scope="row" className="px-4 py-2 text-left font-medium">{week.week}</th>
                <td className="px-4 py-2 text-muted tnum">{week.player_games.toLocaleString()}</td>
                <td className="px-4 py-2 text-right tnum">
                  {week.within_5_points === undefined ? "—" : formatPercent(week.within_5_points)}
                </td>
                <td className="px-4 py-2 text-right tnum">{week.mae.toFixed(2)}</td>
                <td className="px-4 py-2 text-right text-muted tnum">
                  {baseline ? baseline.mae.toFixed(2) : "—"}
                </td>
                <td className="px-4 py-2 text-right"><Margin week={week} /></td>
                <td className="px-4 py-2 text-right text-muted tnum">
                  {formatPercent(week.interval_coverage)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ranOn(entry: LedgerEntry): string {
  return new Date(`${entry.proposed_at.slice(0, 10)}T12:00:00Z`).toLocaleDateString("en-US", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

function LedgerRow({ entry }: { entry: LedgerEntry }) {
  const judgedOnMargin = entry.metric === "margin_over_baseline";
  const study = entry.metric === "research";
  return (
    <li className="border-b border-line px-4 py-4 last:border-b-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="font-medium">{entry.change}</p>
        <span className="flex gap-2">
          {study && <Badge tone="neutral">Research study</Badge>}
          {entry.promoted ? (
            <Badge tone="up">Kept</Badge>
          ) : (
            <Badge tone="neutral">{study ? "Not kept" : "Rejected"}</Badge>
          )}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted">{entry.hypothesis}</p>
      <p className="mt-2 text-sm">
        <span className="text-muted">Result: </span>
        {entry.reason}
      </p>
      {study ? (
        <p className="mt-1 text-xs text-muted">
          Run on {ranOn(entry)}, before the ledger existed, and added to it later. A study measured
          something rather than racing two models, so it has no scores here.
        </p>
      ) : (
        <p className="mt-1 text-xs text-muted tnum">
          {judgedOnMargin ? "Margin over baseline" : "Average error"} {entry.champion_score} →{" "}
          {entry.challenger_score}
          {judgedOnMargin && " (not average error, because this change altered which players are predicted)"}
        </p>
      )}
    </li>
  );
}

function ExperimentList({ entries }: { entries: LedgerEntry[] }) {
  // The ledger is append-only, so studies recorded after the fact sit at the end. Order by when
  // each was run instead. ISO timestamps sort as text, and a stable sort keeps entries with the
  // same timestamp in reverse ledger order.
  const newestFirst = [...entries].reverse().sort((a, b) => (a.proposed_at < b.proposed_at ? 1 : a.proposed_at > b.proposed_at ? -1 : 0));
  const count = `${entries.length} ${entries.length === 1 ? "experiment" : "experiments"}`;
  return (
    <Card>
      <p className="border-b border-line px-4 py-2 text-xs text-muted">
        {entries.length > 4 ? `${count}, newest first. Scroll for older ones.` : `${count}, newest first.`}
      </p>
      <div
        role="region"
        aria-label="Experiments, newest first"
        tabIndex={0}
        className="max-h-[48rem] overflow-y-auto overscroll-contain focus-visible:outline-2 focus-visible:outline-accent"
      >
        <ul>
          {newestFirst.map((entry) => (
            <LedgerRow key={entry.entry_id} entry={entry} />
          ))}
        </ul>
      </div>
    </Card>
  );
}

export function ReportCardView() {
  const meta = useMeta();
  const season = meta.data?.season ?? null;
  const accuracy = useJson<AccuracyFile>(season ? `accuracy/${season}.json` : null);
  const ledger = useJson<LedgerFile>("ledger.json");

  const error = meta.error ?? accuracy.error;
  const loading = meta.loading || accuracy.loading;
  const graded = accuracy.data?.weeks ?? [];
  const total = accuracy.data?.season_to_date ?? null;

  return (
    <>
      <PageHeader
        title="Report card"
        subtitle="Projections are written down before kickoff and never changed, so this page measures forecasts, not hindsight. If the model is losing to a plain average, it says so here."
      />

      {error ? (
        <ErrorState message={error.message} />
      ) : loading ? (
        <Skeleton className="h-64 w-full rounded-2xl" />
      ) : (
        <div className="flex flex-col gap-8">
          <Card as="section" className="p-5">
            <SectionTitle title="Where things stand" />
            <p className="text-pretty">{accuracy.data?.verdict}</p>
            {total && (
              <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
                <div>
                  <dt className="text-xs text-muted">Average error</dt>
                  <dd className="text-xl font-semibold tnum">{total.mae.toFixed(2)}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Player-games</dt>
                  <dd className="text-xl font-semibold tnum">
                    {total.player_games.toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">Margin over baseline</dt>
                  <dd className="text-xl font-semibold"><Margin week={total} /></dd>
                </div>
                <div>
                  <dt className="text-xs text-muted">80% range hit</dt>
                  <dd className="text-xl font-semibold tnum">
                    {formatPercent(total.interval_coverage)}
                  </dd>
                </div>
              </dl>
            )}
          </Card>

          <section>
            <SectionTitle
              title="Week by week"
              description="How many projections landed within 5 points of the real score, week by week. Accuracy depends on which players are included, so each week also shows its player count."
            />
            {graded.length === 0 ? (
              <EmptyState
                title="Nothing graded yet"
                message="A week is graded once its games have been played."
              />
            ) : (
              <div className="flex flex-col gap-4">
                <Card className="p-5">
                  <AccuracyHistoryChart title="Projections within 5 points, by week" series={withinSeries(graded)} />
                </Card>
                <Card>
                  <WeeklyTable weeks={graded} />
                </Card>
              </div>
            )}
          </section>

          <section>
            <SectionTitle
              title="What has been tried"
              description="Every change I've tested against the current model, including the ones that failed. A change is kept only if it beats the current model on weeks neither was trained on."
            />
            {ledger.data && ledger.data.entries.length > 0 ? (
              <ExperimentList entries={ledger.data.entries} />
            ) : (
              <EmptyState title="No experiments graded yet" />
            )}
          </section>

          <section>
            <SectionTitle title="Key" />
            <Card className="p-5">
              <dl className="flex flex-col gap-4 text-sm">
                <div>
                  <dt className="font-medium">Within 5 points</dt>
                  <dd className="text-muted">
                    The share of projections that landed within 5 fantasy points of the real score, either side. A projection of 18 counts if he scored anywhere from 13 to 23.
                  </dd>
                </div>
                <div>
                  <dt className="font-medium">Best simple average</dt>
                  <dd className="text-muted">
                    A plain average of a player&apos;s recent games, the simplest guess there is. It is the dashed line on the chart. The model has to beat it to be worth anything.
                  </dd>
                </div>
                <div>
                  <dt className="font-medium">Average error</dt>
                  <dd className="text-muted">
                    The average distance between the projection and the real score, in fantasy points. Better players are more variable, so it goes up when the player group gets stricter even if the model improves. Only compare it across weeks with the same group of players.
                  </dd>
                </div>
                <div>
                  <dt className="font-medium">Margin over baseline</dt>
                  <dd className="text-muted">
                    How much better than using the player&apos;s own recent average, measured on the same players. I treat anything under 0.15 as too small to claim.
                  </dd>
                </div>
                <div>
                  <dt className="font-medium">80% range hit</dt>
                  <dd className="text-muted">
                    How often the real score landed inside the range shown with the projection. It should be close to 80%. Much lower means the ranges are too narrow, and much higher means they are wider than they need to be.
                  </dd>
                </div>
                <div>
                  <dt className="font-medium">The frozen control</dt>
                  <dd className="text-muted">
                    A model fixed before the season and never updated, scored on the same games. If the live model isn&apos;t beating it, nothing I&apos;ve added during the season has helped.
                  </dd>
                </div>
              </dl>
            </Card>
          </section>
        </div>
      )}
    </>
  );
}
