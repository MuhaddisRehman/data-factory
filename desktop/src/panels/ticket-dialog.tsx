import { useState, useEffect } from "preact/hooks";

import type { TicketForm, DraftStatus, EngineAddress } from "../api/types";

import { model } from "../state/store";
import { postCommand } from "../api/engine-client";

const DRAFT_POLL_MILLISECONDS = 1500;
/** The form as typed: list fields stay one text each, so a new line can be typed. */
type FormText = Omit<TicketForm, "acceptance" | "files" | "test_files"> & {
    acceptance: string;
    files: string;
    test_files: string;
};

const EMPTY_FORM: FormText = {
    acceptance: "",
    difficulty: "medium",
    files: "",
    kind: "impl",
    summary: "",
    test_files: "",
    with_tests: true,
};

export function linesOf(text: string): string[] {
    return text
        .split("\n")
        .map(line => line.trim())
        .filter(Boolean);
}

/** What /api/tickets/add takes. */
export function toTicketForm(text: FormText): TicketForm {
    return {
        ...text,
        acceptance: linesOf(text.acceptance),
        files: linesOf(text.files),
        test_files: linesOf(text.test_files),
    };
}

/** A drafted ticket, ready to edit. */
export function toFormText(form: TicketForm): FormText {
    return {
        ...EMPTY_FORM,
        ...form,
        acceptance: form.acceptance.join("\n"),
        files: form.files.join("\n"),
        test_files: form.test_files.join("\n"),
    };
}

function messageOf(error: unknown): string {
    return error instanceof Error ? error.message : String(error);
}

/**
 * A new sticky note: write it yourself, or describe it in a few words and let an agent draft it.
 * A draft only fills the form; nothing is created until you press Pin it.
 */
export function TicketDialog({
    address,
    onClose,
}: {
    address: EngineAddress;
    onClose: () => void;
}) {
    const state = model.value.state;
    const templates = state?.templates ?? [];
    const lanes = (state?.lanes ?? []).filter(lane => lane.isEnabled).map(lane => lane.name);
    const [form, setForm] = useState<FormText>(EMPTY_FORM);
    const [idea, setIdea] = useState("");
    const [template, setTemplate] = useState(templates[0] ?? "Feature");
    const [lane, setLane] = useState(lanes[0] ?? "");
    const [draftId, setDraftId] = useState("");
    const [message, setMessage] = useState("");

    useEffect(() => {
        if (!draftId) {
            return undefined;
        }
        const timer = window.setInterval(async () => {
            try {
                const status = (await postCommand(address, "/api/tickets/draft/status", {
                    id: draftId,
                })) as DraftStatus;
                setMessage(status.message);
                if (status.state !== "working") {
                    setDraftId("");
                    if (status.ticket) {
                        setForm(toFormText(status.ticket));
                    }
                }
            } catch (error) {
                setDraftId("");
                setMessage(messageOf(error));
            }
        }, DRAFT_POLL_MILLISECONDS);
        return () => window.clearInterval(timer);
    }, [address, draftId]);

    const draft = async () => {
        setMessage("");
        try {
            const id = (await postCommand(address, "/api/tickets/draft", {
                idea,
                lane,
                template,
            })) as string;
            setDraftId(id);
            setMessage(`${lane} is reading the project…`);
        } catch (error) {
            setMessage(messageOf(error));
        }
    };

    const create = async (event: Event) => {
        event.preventDefault();
        try {
            const keys = (await postCommand(address, "/api/tickets/add", {
                ...toTicketForm(form),
            })) as string[];
            setMessage(`Pinned ${keys.join(" and ")} to the board.`);
            onClose();
        } catch (error) {
            setMessage(messageOf(error));
        }
    };

    const change = (patch: Partial<FormText>) => setForm({ ...form, ...patch });

    return (
        <div className="dialog-backdrop">
            <div className="dialog" role="dialog" aria-modal="true" aria-label="New sticky note">
                <form className="dialog-form" onSubmit={create}>
                    <header className="dialog-head">
                        <h2>New sticky note 📝</h2>
                        <button type="button" onClick={onClose}>
                            Close
                        </button>
                    </header>
                    <fieldset>
                        <legend>Draft it with an agent</legend>
                        <label htmlFor="draft-idea">
                            What do you want?
                            <textarea
                                id="draft-idea"
                                rows={2}
                                value={idea}
                                onInput={event => setIdea(event.currentTarget.value)}
                            />
                        </label>
                        <div className="row">
                            <label htmlFor="draft-template">
                                Kind
                                <select
                                    id="draft-template"
                                    value={template}
                                    onChange={event => setTemplate(event.currentTarget.value)}
                                >
                                    {templates.map(name => (
                                        <option key={name}>{name}</option>
                                    ))}
                                </select>
                            </label>
                            <label htmlFor="draft-lane">
                                Agent
                                <select
                                    id="draft-lane"
                                    value={lane}
                                    onChange={event => setLane(event.currentTarget.value)}
                                >
                                    {lanes.map(name => (
                                        <option key={name}>{name}</option>
                                    ))}
                                </select>
                            </label>
                            <button
                                type="button"
                                disabled={!idea.trim() || !lane || Boolean(draftId)}
                                onClick={draft}
                            >
                                {draftId ? "Drafting…" : "Draft it"}
                            </button>
                        </div>
                    </fieldset>
                    <label htmlFor="ticket-summary">
                        Summary
                        <input
                            id="ticket-summary"
                            value={form.summary}
                            onInput={event => change({ summary: event.currentTarget.value })}
                        />
                    </label>
                    <div className="row">
                        <label htmlFor="ticket-kind">
                            Kind
                            <select
                                id="ticket-kind"
                                value={form.kind}
                                onChange={event => change({ kind: event.currentTarget.value })}
                            >
                                <option value="impl">code</option>
                                <option value="tests">tests</option>
                            </select>
                        </label>
                        <label htmlFor="ticket-difficulty">
                            Difficulty
                            <select
                                id="ticket-difficulty"
                                value={form.difficulty}
                                onChange={event =>
                                    change({ difficulty: event.currentTarget.value })
                                }
                            >
                                <option>easy</option>
                                <option>medium</option>
                                <option>hard</option>
                            </select>
                        </label>
                    </div>
                    <label htmlFor="ticket-files">
                        Files it touches (one per line)
                        <textarea
                            id="ticket-files"
                            rows={2}
                            value={form.files}
                            onInput={event => change({ files: event.currentTarget.value })}
                        />
                    </label>
                    <label htmlFor="ticket-acceptance">
                        Acceptance (one per line)
                        <textarea
                            id="ticket-acceptance"
                            rows={3}
                            value={form.acceptance}
                            onInput={event => change({ acceptance: event.currentTarget.value })}
                        />
                    </label>
                    {form.kind === "impl" ? (
                        <label htmlFor="ticket-with-tests" className="check">
                            <input
                                id="ticket-with-tests"
                                type="checkbox"
                                checked={form.with_tests}
                                onChange={event =>
                                    change({ with_tests: event.currentTarget.checked })
                                }
                            />
                            Add a tests ticket for another agent
                        </label>
                    ) : null}
                    {form.kind === "impl" && form.with_tests ? (
                        <label htmlFor="ticket-test-files">
                            Test files (one per line)
                            <textarea
                                id="ticket-test-files"
                                rows={2}
                                value={form.test_files}
                                onInput={event => change({ test_files: event.currentTarget.value })}
                            />
                        </label>
                    ) : null}
                    {message ? (
                        <p className="dialog-message" role="status">
                            {message}
                        </p>
                    ) : null}
                    <footer className="dialog-foot">
                        <button className="primary" type="submit" disabled={!form.summary.trim()}>
                            Pin it to the board
                        </button>
                    </footer>
                </form>
            </div>
        </div>
    );
}
