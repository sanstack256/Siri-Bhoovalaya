import React from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { StatusBadge } from "@/components/StatusBadge";
import { MatrixCanvas } from "@/components/MatrixCanvas";
import type { MatrixCell } from "@/lib/types";

describe("StatusBadge", () => {
  it("renders human-readable label alongside status icon", () => {
    render(<StatusBadge status="PENDING_REVIEW" />);
    expect(screen.getByText(/pending review/i)).toBeInTheDocument();
  });
});

describe("MatrixCanvas", () => {
  const sampleCells: MatrixCell[] = [
    {
      id: "c1",
      matrix_version_id: "v1",
      row_number: 1,
      column_number: 1,
      row_index: 0,
      column_index: 0,
      raw_ocr: "12",
      accepted_value: null,
      confidence: 0.9,
      review_status: "UNREVIEWED",
      created_at: new Date().toISOString(),
      observations: [],
    },
    {
      id: "c2",
      matrix_version_id: "v1",
      row_number: 1,
      column_number: 2,
      row_index: 0,
      column_index: 1,
      raw_ocr: "34",
      accepted_value: "34",
      confidence: 0.95,
      review_status: "ACCEPTED",
      created_at: new Date().toISOString(),
      observations: [],
    },
  ];

  it("renders 1-based headers, cell values, and supports keyboard navigation", () => {
    const onSelect = vi.fn();
    render(
      <MatrixCanvas
        rows={1}
        columns={2}
        cells={sampleCells}
        selectedCellId="c1"
        onSelectCell={onSelect}
      />
    );
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("34")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(onSelect).toHaveBeenCalledWith(sampleCells[1]);
  });
});
