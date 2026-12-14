import { model } from "../state/store";

const FEED_LINES_SHOWN = 40;

/** The latest engine log lines, newest first. */
export function Feed() {
    const lines = model.value.feed.slice(-FEED_LINES_SHOWN).reverse();
    return (
        <ol className="feed" aria-label="What happened">
            {lines.map((line, index) => (
                // eslint-disable-next-line react/no-array-index-key -- log lines repeat; order is stable
                <li key={`${index}-${line}`}>{line}</li>
            ))}
        </ol>
    );
}
