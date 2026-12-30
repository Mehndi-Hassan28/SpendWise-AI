import type { ReactNode } from "react";
import { EmptyState } from "@/components/ui/empty-state";

export type DataTableColumn<Row> = {
  key: string;
  header: string;
  cell: (row: Row) => ReactNode;
  className?: string;
};

type DataTableProps<Row> = {
  columns: DataTableColumn<Row>[];
  rows: Row[];
  getRowKey: (row: Row) => string;
  emptyTitle?: string;
  emptyDescription?: string;
};

export function DataTable<Row>({ columns, rows, getRowKey, emptyTitle, emptyDescription }: DataTableProps<Row>) {
  if (rows.length === 0) {
    return <EmptyState title={emptyTitle ?? "Nothing here yet"} description={emptyDescription ?? "New items will appear here when they are available."} />;
  }

  return (
    <div className="data-table-scroll" role="region" aria-label="Data table" tabIndex={0}>
      <table className="data-table">
        <thead><tr>{columns.map((column) => <th className={column.className} key={column.key} scope="col">{column.header}</th>)}</tr></thead>
        <tbody>{rows.map((row) => <tr key={getRowKey(row)}>{columns.map((column) => <td className={column.className} key={column.key}>{column.cell(row)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
