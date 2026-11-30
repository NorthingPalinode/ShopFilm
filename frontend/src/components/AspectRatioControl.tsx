import { RectangleHorizontal, RectangleVertical } from "lucide-react";
import { ASPECT_RATIOS, aspectLabel } from "../lib/production";
import type { AspectRatio } from "../lib/types";

export function AspectRatioControl({ value, onChange, disabled, label = "视频画幅" }: {
  value: AspectRatio;
  onChange: (value: AspectRatio) => void;
  disabled?: boolean;
  label?: string;
}) {
  return <div className="studio-filters aspect-ratio-control" role="group" aria-label={label}>
    {ASPECT_RATIOS.map((ratio) => {
      const Icon = ratio === "16:9" ? RectangleHorizontal : RectangleVertical;
      return <button key={ratio} type="button" aria-pressed={value === ratio} disabled={disabled} onClick={() => onChange(ratio)}>
        <Icon className="size-4" aria-hidden="true" />{aspectLabel(ratio)}
      </button>;
    })}
  </div>;
}
