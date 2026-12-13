import type { ComponentProps } from "react";
import ReactDiffViewer from "react-diff-viewer-continued";
import type { StepView } from "../types";

type DiffStyles = NonNullable<ComponentProps<typeof ReactDiffViewer>["styles"]>;

export const FLOW_DIFF_STYLES: DiffStyles = {
  variables: {
    light: {
      diffViewerBackground: "#f8fafc",
      addedBackground: "#f8fafc",
      removedBackground: "#f8fafc",
      emptyLineBackground: "#f8fafc",
      gutterBackground: "#f1f5f9",
      gutterBackgroundDark: "#e2e8f0",
      addedGutterBackground: "#dcfce7",
      removedGutterBackground: "#fee2e2",
      wordAddedBackground: "#bbf7d0",
      wordRemovedBackground: "#fecaca",
      diffViewerTitleBackground: "#f1f5f9",
      diffViewerTitleBorderColor: "#cbd5e1",
    },
  },
  diffContainer: {
    minWidth: "unset",
    fontFamily: "inherit",
    border: "1px solid #cbd5e1",
    borderRadius: "10px",
    overflow: "hidden",
  },
  titleBlock: {
    height: "auto",
    overflow: "visible",
    padding: "8px 12px",
    "& > pre": {
      margin: 0,
      padding: 0,
      border: "none",
      borderRadius: 0,
      background: "transparent",
      boxShadow: "none",
      fontWeight: 700,
      fontSize: "12.5px",
      color: "#0f172a",
      whiteSpace: "pre-wrap",
      wordBreak: "break-word",
    },
  },
  line: {
    "&:first-of-type td::before": {
      top: "50%",
    },
    "&:first-of-type td::after": {
      display: "none",
    },
    "&:last-of-type td::before": {
      bottom: "50%",
    },
  },
  gutter: {
    minWidth: "40px",
    width: "40px",
    padding: "0 6px",
    "&&": {
      verticalAlign: "middle",
    },
  },
  marker: {
    width: "24px",
    paddingLeft: "6px",
    paddingRight: "6px",
    "&&": {
      verticalAlign: "middle",
    },
  },
  content: {
    position: "relative",
    overflow: "visible",
    padding: "8px 12px",
    "&&": {
      verticalAlign: "middle",
    },
    "&::before": {
      content: '""',
      position: "absolute",
      left: "32px",
      top: 0,
      bottom: 0,
      width: "2px",
      background: "#94a3b8",
      zIndex: 1,
      pointerEvents: "none",
    },
    "&::after": {
      content: '""',
      position: "absolute",
      left: "29px",
      top: "2px",
      width: 0,
      height: 0,
      borderLeft: "4px solid transparent",
      borderRight: "4px solid transparent",
      borderTop: "5px solid #94a3b8",
      zIndex: 3,
      pointerEvents: "none",
    },
  },
  contentText: {
    position: "relative",
    zIndex: 2,
    border: "1px solid #cbd5e1",
    borderRadius: "8px",
    padding: "6px 10px",
    background: "#ffffff",
    boxShadow: "0 1px 2px rgba(15, 23, 42, 0.05)",
    fontFamily: "inherit",
    fontSize: "12.5px",
  },
  diffAdded: {
    "& > ins, & > div": {
      background: "#f0fdf4",
      borderColor: "#86efac",
      color: "#14532d",
    },
  },
  diffRemoved: {
    "& > del, & > div": {
      background: "#fef2f2",
      borderColor: "#fca5a5",
      color: "#7f1d1d",
    },
  },
  emptyLine: {
    "&::before": {
      background: "transparent",
      borderLeft: "2px dashed #cbd5e1",
    },
    "&::after": {
      display: "none",
    },
    "& > div": {
      border: "none",
      background: "transparent",
      boxShadow: "none",
      minHeight: "30px",
    },
  },
};

export function formatStepsForDiff(steps: StepView[]): string {
  return steps.map((step) => `#${step.index} ${step.summary}`).join("\n");
}

interface FlowDiffViewerProps {
  leftSteps: StepView[];
  rightSteps: StepView[];
  leftTitle?: string;
  rightTitle?: string;
  splitView?: boolean;
  showDiffOnly?: boolean;
  hideLineNumbers?: boolean;
}

export function FlowDiffViewer({
  leftSteps,
  rightSteps,
  leftTitle,
  rightTitle,
  splitView = true,
  showDiffOnly = false,
  hideLineNumbers = false,
}: FlowDiffViewerProps) {
  return (
    <ReactDiffViewer
      oldValue={formatStepsForDiff(leftSteps)}
      newValue={formatStepsForDiff(rightSteps)}
      splitView={splitView}
      showDiffOnly={showDiffOnly}
      hideLineNumbers={hideLineNumbers}
      styles={FLOW_DIFF_STYLES}
      leftTitle={leftTitle}
      rightTitle={rightTitle}
    />
  );
}
