"use client";

import { useState } from "react";

/** Card with a title, a one-line takeaway, and a "table" toggle so every chart has a non-visual form. */
export default function ChartCard({ title, note, children, table }: {
  title: string;
  note?: string;
  children: React.ReactNode;
  table?: { columns: string[]; rows: (string | number)[][] };
}) {
  const [showTable, setShowTable] = useState(false);
  return (
    <section className="rounded border bg-white p-5">
      <div className="mb-3 flex items-baseline gap-3">
        <h2 className="font-semibold">{title}</h2>
        {table && (
          <button className="ml-auto text-xs text-zinc-500 underline" onClick={() => setShowTable((v) => !v)}>
            {showTable ? "Show chart" : "Show table"}
          </button>
        )}
      </div>
      {note && <p className="mb-3 text-sm text-zinc-600">{note}</p>}
      {showTable && table ? (
        <table className="w-full text-left text-sm">
          <thead><tr className="border-b text-zinc-500">{table.columns.map((c) => <th key={c} className="py-1 pr-4 font-medium">{c}</th>)}</tr></thead>
          <tbody>{table.rows.map((r, i) => <tr key={i} className="border-b last:border-0">{r.map((v, j) => <td key={j} className="py-1 pr-4">{v}</td>)}</tr>)}</tbody>
        </table>
      ) : children}
    </section>
  );
}
