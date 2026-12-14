import "pixi.js/unsafe-eval"; // lets Pixi run under the app's CSP, which has no 'unsafe-eval'
import { Text, Graphics, Container, Application } from "pixi.js";

import type { Lane, Session, EngineState } from "../api/types";

import { laneColour } from "./lane-looks";
import { FrameBudget } from "./frame-budget";

const STAGE_WIDTH = 1600;
const STAGE_HEIGHT = 1000;
const FLOOR_Y = 560;
const DESK_Y = 640;
const SEAT_WIDTH = 240; // one desk per session
const POD_GAP = 70; // between lanes
const PODS_LEFT = 120;
const PODS_RIGHT_MARGIN = 80;
const CLOSED_DARKNESS = 0.55;
const LOW_POWER_FPS = 30;
const LOW_POWER_RESOLUTION = 0.5;
const LABEL_STYLE = {
    fill: 0x4a3b2f,
    fontFamily: "system-ui, sans-serif",
    fontSize: 26,
    fontWeight: "600",
} as const;
const BADGE_STYLE = { ...LABEL_STYLE, fill: 0xffffff, fontSize: 20 } as const;

function drawRoom(): Container {
    const room = new Container();
    room.addChild(new Graphics().rect(0, 0, STAGE_WIDTH, FLOOR_Y).fill(0xf3e3cf));
    room.addChild(
        new Graphics().rect(0, FLOOR_Y, STAGE_WIDTH, STAGE_HEIGHT - FLOOR_Y).fill(0xd9b98f)
    );
    room.addChild(new Graphics().roundRect(80, 120, 420, 300, 18).fill(0xfffaf0));
    room.addChild(new Graphics().roundRect(1180, 110, 240, 170, 14).fill(0xbfe3f7));
    return room;
}

type SeatState = "off" | "resting" | "waiting" | "working";

function seatState(lane: Lane, session: Session): SeatState {
    if (!lane.isEnabled) {
        return "off";
    }
    if (session.ticket) {
        return "working";
    }
    return lane.state === "resting" ? "resting" : "waiting";
}

/** One session: a bean at its own desk, with a number badge when its lane has several. */
class SessionSeat {
    readonly view = new Container();

    private readonly bean = new Graphics();

    private readonly screen = new Graphics();

    private readonly badge = new Container();

    private readonly badgeText = new Text({ style: BADGE_STYLE, text: "" });

    private phase = Math.random() * Math.PI * 2;

    private state: SeatState = "waiting";

    constructor() {
        const desk = new Graphics().roundRect(-110, 0, 220, 28, 8).fill(0xa87b54);
        desk.roundRect(-96, 28, 18, 120, 6)
            .fill(0x8c6440)
            .roundRect(78, 28, 18, 120, 6)
            .fill(0x8c6440);
        this.badgeText.anchor.set(0.5);
        this.badge.addChild(new Graphics().circle(0, 0, 17).fill(0x4a3b2f), this.badgeText);
        this.badge.position.set(52, -172);
        this.view.addChild(this.bean, desk, this.screen, this.badge);
    }

    update(lane: Lane, session: Session): void {
        this.state = seatState(lane, session);
        const colour = this.state === "off" ? 0xc9c2b8 : laneColour(lane.name);
        // The bean sits behind the desk with its face above the laptop.
        this.bean.clear().ellipse(0, -110, 62, 76).fill(colour);
        this.bean.circle(-20, -138, 7).circle(20, -138, 7).fill(0x2b2b2b);
        const screenColour = this.state === "working" ? 0x9fe7b0 : 0x3b3b4f;
        this.screen.clear().roundRect(-50, -60, 100, 56, 8).fill(screenColour);
        this.badge.visible = lane.sessions.length > 1;
        this.badgeText.text = String(session.slot);
        this.view.alpha = this.state === "off" ? 0.55 : 1;
    }

    tick(deltaSeconds: number): void {
        const speed = this.state === "working" ? 6 : 1.6;
        this.phase += deltaSeconds * speed;
        const bounce = this.state === "resting" ? 0 : Math.sin(this.phase) * 3;
        this.bean.y = this.state === "working" ? -10 + bounce : bounce;
        this.bean.scale.y = this.state === "resting" ? 0.92 : 1;
    }
}

/** A lane's desk pod: one seat per session, the lane's name underneath. */
class LanePod {
    readonly view = new Container();

    private readonly seats: SessionSeat[] = [];

    private readonly label = new Text({ style: LABEL_STYLE, text: "" });

    constructor() {
        this.label.anchor.set(0.5, 0);
        this.view.addChild(this.label);
    }

    get width(): number {
        return Math.max(1, this.seats.length) * SEAT_WIDTH;
    }

    update(lane: Lane): void {
        while (this.seats.length < lane.sessions.length) {
            const seat = new SessionSeat();
            this.seats.push(seat);
            this.view.addChild(seat.view);
        }
        while (this.seats.length > lane.sessions.length) {
            this.seats.pop()?.view.destroy({ children: true });
        }
        lane.sessions.forEach((session, index) => {
            this.seats[index].update(lane, session);
            this.seats[index].view.x = SEAT_WIDTH / 2 + index * SEAT_WIDTH;
        });
        this.label.text = lane.name;
        this.label.position.set(this.width / 2, 160);
    }

    tick(deltaSeconds: number): void {
        for (const seat of this.seats) {
            seat.tick(deltaSeconds);
        }
    }
}

/**
 * The PixiJS workshop. For now it draws the room and a desk pod per lane, one bean per session,
 * on live data; M1b ports the full preview.
 */
export class WorkshopScene {
    private readonly app = new Application();

    private readonly pods = new Map<string, LanePod>();

    private readonly lanesLayer = new Container();

    private readonly darkness = new Graphics();

    private readonly budget = new FrameBudget();

    isLowPower = false;

    async mount(host: HTMLElement): Promise<void> {
        await this.app.init({
            antialias: true,
            autoDensity: true,
            background: 0x2a2320,
            preference: "webgl",
            resizeTo: host,
        });
        host.appendChild(this.app.canvas);
        const roomMask = new Graphics().rect(0, 0, STAGE_WIDTH, STAGE_HEIGHT).fill(0xffffff);
        this.app.stage.addChild(drawRoom(), this.lanesLayer, this.darkness, roomMask);
        this.app.stage.mask = roomMask;
        this.darkness.rect(0, 0, STAGE_WIDTH, STAGE_HEIGHT).fill(0x0b0b1a);
        this.darkness.alpha = CLOSED_DARKNESS;
        this.app.ticker.add(ticker => this.tick(ticker.deltaMS));
        this.app.renderer.on("resize", () => this.fit());
        this.fit();
        document.addEventListener("visibilitychange", this.onVisibility);
    }

    show(state: EngineState): void {
        const seen = new Set<string>();
        let x = PODS_LEFT;
        for (const lane of state.lanes) {
            seen.add(lane.name);
            let pod = this.pods.get(lane.name);
            if (!pod) {
                pod = new LanePod();
                this.pods.set(lane.name, pod);
                this.lanesLayer.addChild(pod.view);
            }
            pod.update(lane);
            pod.view.position.set(x, DESK_Y);
            x += pod.width + POD_GAP;
        }
        for (const [name, pod] of this.pods) {
            if (!seen.has(name)) {
                pod.view.destroy({ children: true });
                this.pods.delete(name);
            }
        }
        // Many sessions: shrink the row of desks so it still fits the room.
        const rowWidth = x - POD_GAP - PODS_LEFT;
        const room = STAGE_WIDTH - PODS_LEFT - PODS_RIGHT_MARGIN;
        const scale = rowWidth > room ? room / rowWidth : 1;
        this.lanesLayer.scale.set(scale);
        this.lanesLayer.position.set(PODS_LEFT * (1 - scale), DESK_Y * (1 - scale));
        this.darkness.alpha = state.isRunning ? 0 : CLOSED_DARKNESS;
    }

    destroy(): void {
        document.removeEventListener("visibilitychange", this.onVisibility);
        this.app.destroy(true, { children: true });
    }

    private readonly onVisibility = (): void => {
        if (document.hidden) {
            this.app.ticker.stop();
        } else {
            this.app.ticker.start();
        }
    };

    private readonly reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

    private tick(deltaMilliseconds: number): void {
        if (!this.isLowPower && this.budget.add(deltaMilliseconds)) {
            this.enterLowPower();
        }
        if (this.reducedMotion.matches) {
            return;
        }
        for (const pod of this.pods.values()) {
            pod.tick(deltaMilliseconds / 1000);
        }
    }

    private enterLowPower(): void {
        this.isLowPower = true;
        this.app.ticker.maxFPS = LOW_POWER_FPS;
        this.app.renderer.resolution = LOW_POWER_RESOLUTION;
        this.fit();
    }

    private fit(): void {
        const { height, width } = this.app.screen;
        const scale = Math.min(width / STAGE_WIDTH, height / STAGE_HEIGHT);
        this.app.stage.scale.set(scale);
        this.app.stage.position.set(
            (width - STAGE_WIDTH * scale) / 2,
            (height - STAGE_HEIGHT * scale) / 2
        );
    }
}

/** True when this web view can give Pixi a WebGL context. */
export function hasWebGl(): boolean {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl2") ?? canvas.getContext("webgl"));
}
