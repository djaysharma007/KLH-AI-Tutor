import type { SlideItem } from "../types";

interface SlideCanvasProps {
  courseTitle: string;
  level: string;
  lengthMin: number;
  slide: SlideItem;
  activeBulletIdx: number;
  notice?: string | null;
  onSelectBullet?: (idx: number) => void;
}

export function SlideCanvas({
  courseTitle,
  level,
  lengthMin,
  slide,
  activeBulletIdx,
  notice,
  onSelectBullet,
}: SlideCanvasProps) {
  if (slide.layout === "title") {
    return (
      <div className="slide-frame title-slide" data-slide={slide.slide_no}>
        <div style={{ padding: "16px 20px", display: "flex", justifyContent: "flex-end" }}>
          <div className="slide-logo">KLH AI</div>
        </div>
        <div className="slide-body" style={{ paddingLeft: 32, paddingRight: 112 }}>
          <div style={{ fontSize: 32, fontWeight: 700, lineHeight: 1.2 }}>{slide.title}</div>
          <div style={{ fontSize: 20, opacity: 0.92 }}>{slide.subtitle || courseTitle}</div>
          <div style={{ fontSize: 14, opacity: 0.9 }}>
            Level: {level} | Target length: {lengthMin} min
          </div>
          {(slide.notice || notice) && (
            <div className="slide-notice-box">Notice: {slide.notice || notice}</div>
          )}
        </div>
        <div className="slide-footer">
          <span>{courseTitle}</span>
          <span>Slide {slide.slide_no}</span>
        </div>
      </div>
    );
  }

  const isTwoCol = slide.layout === "two_column" || slide.layout === "worked_example";
  const mid = Math.max(1, Math.ceil(slide.bullets.length / 2));

  return (
    <div className="slide-frame" data-slide={slide.slide_no}>
      <div className="slide-header">
        <div className="slide-header-title">{slide.title}</div>
        <div className="slide-logo">KLH AI</div>
      </div>

      <div className="slide-body" style={{ paddingRight: 108 }}>
        {isTwoCol ? (
          <div className="slide-columns">
            <div>
              <div className="slide-col-head left">{slide.left_label || "Given"}</div>
              {slide.bullets.slice(0, mid).map((b, i) => (
                <div
                  key={b.id}
                  onClick={() => onSelectBullet?.(i)}
                  style={{ cursor: onSelectBullet ? "pointer" : "default" }}
                  className={`slide-bullet ${activeBulletIdx === i ? "active-bullet" : ""}`}
                >
                  {b.text}
                  {b.source && (
                    <span style={{ fontSize: 12, marginLeft: 6, opacity: 0.8 }}>
                      [{b.source.file}, p.{b.source.page}]
                    </span>
                  )}
                </div>
              ))}
            </div>
            <div>
              <div className="slide-col-head right">{slide.right_label || "Steps and result"}</div>
              {slide.bullets.slice(mid).map((b, i) => {
                const idx = mid + i;
                return (
                  <div
                    key={b.id}
                    onClick={() => onSelectBullet?.(idx)}
                    style={{ cursor: onSelectBullet ? "pointer" : "default" }}
                    className={`slide-bullet ${activeBulletIdx === idx ? "active-bullet" : ""}`}
                  >
                    {b.text}
                    {b.source && (
                      <span style={{ fontSize: 12, marginLeft: 6, opacity: 0.8 }}>
                        [{b.source.file}, p.{b.source.page}]
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {slide.bullets.map((b, idx) => (
              <div
                key={b.id}
                onClick={() => onSelectBullet?.(idx)}
                style={{ cursor: onSelectBullet ? "pointer" : "default" }}
                className={`slide-bullet ${activeBulletIdx === idx ? "active-bullet" : ""}`}
              >
                {slide.layout === "objectives" ? `${idx + 1}. ` : "- "}
                {b.text}
                {b.source && (
                  <span style={{ fontSize: 12, marginLeft: 6, opacity: 0.8 }}>
                    [{b.source.file}, p.{b.source.page}]
                  </span>
                )}
              </div>
            ))}
          </div>
        )}

        {slide.layout === "summary" && slide.check_question && (
          <div className="slide-check-box">Check question: {slide.check_question}</div>
        )}
      </div>

      <div className="slide-footer">
        <span>
          {courseTitle}
          {slide.citation_footer ? ` | ${slide.citation_footer}` : ""}
        </span>
        <span>Slide {slide.slide_no}</span>
      </div>
    </div>
  );
}
