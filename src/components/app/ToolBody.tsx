"use client";

import { StructureToggleList } from "@/components/StructureToggleList";
import { CutPanel } from "@/components/tools/CutPanel";
import { DissectionPanel } from "@/components/tools/DissectionPanel";
import { PracticePanel } from "@/components/tools/PracticePanel";
import { StudyPanel } from "@/components/tools/StudyPanel";
import { ArPanel } from "./ArPanel";
import { ComparePanel } from "./ComparePanel";
import { ReviewPanel } from "./ReviewPanel";
import { ArmPanel, LayersPanel, NotePanel, ShapePanel } from "./ToolPanels";
import type { ViewerController } from "./useViewerController";

/** Content of the open tool, the same on phones (sheet over the dock) and on desktop (panel or popover). */
export function ToolBody({ ctl, wide = false }: { ctl: ViewerController; wide?: boolean }) {
  switch (ctl.tool) {
    case "layers":
      return <LayersPanel ctl={ctl} onStructures={() => ctl.setTool("structures")} />;
    case "cut":
      return <CutPanel cut={ctl.cut} onChange={ctl.setCut} report={ctl.section} selected={ctl.selected} onSelect={(structure) => (structure ? ctl.openDetails(structure) : ctl.deselect())} />;
    case "shape":
      return <ShapePanel ctl={ctl} columns={wide ? 2 : 3} />;
    case "arm":
      return <ArmPanel ctl={ctl} factCount={wide ? 3 : 2} columns={wide ? 2 : 4} />;
    case "note":
      return <NotePanel ctl={ctl} />;
    case "study":
      return <StudyPanel ctl={ctl} />;
    case "quiz":
      return <PracticePanel ctl={ctl} />;
    case "dissection":
      return <DissectionPanel dissection={ctl.dissection} onChange={ctl.setDissection} />;
    case "structures":
      return <StructureToggleList visibility={ctl.visibility} onToggle={ctl.toggleStructure} embedded steps={ctl.stepStructures} allow={ctl.allowed} />;
    case "compare":
      return <ComparePanel ctl={ctl} />;
    case "ar":
      return <ArPanel ctl={ctl} />;
    case "review":
      return <ReviewPanel ctl={ctl} />;
    default:
      return null;
  }
}
