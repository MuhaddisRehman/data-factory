import { model } from "../state/store";

const FEED_LINES_SHOWN = 40;

/** The latest engine log lines, newest first. */
export function Feed() {
    const entries = model.value.feed.slice(-FEED_LINES_SHOWN).reverse();
    return (
        <section aria-label="What happened">
            <h2 className="side-title">Storybook</h2>
            <ol className="feed">
                {entries.map((entry, index) => (
                    <li
                        // eslint-disable-next-line react/no-array-index-key -- lines repeat; order is stable
                        key={`${index}-${entry.line}`}
                        className={`feed-${entry.event?.kind ?? "note"}`}
                    >
                        {entry.line}
                    </li>
                ))}
            </ol>
        </section>
    );
}
