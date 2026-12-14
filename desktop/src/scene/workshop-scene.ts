import "pixi.js/unsafe-eval"; // lets Pixi run under the app's CSP, which has no 'unsafe-eval'
import { Text, Graphics, Container, Application } from "pixi.js";

import type { Lane, EngineState } from "../api/types";

import { laneColour } from "./lane-looks";
import { FrameBudget } from "./frame-budget";

const STAGE_WIDTH = 1600;
const STAGE_HEIGHT = 1000;
const FLOOR_Y = 560;
const DESK_SPACING = 300;
const FIRST_DESK_X = 340;
const DESK_Y = 640;
const CLOSED_DARKNESS = 0.55;
const LOW_POWER_FPS = 30;
const LOW_POWER_RESOLUTION = 0.5;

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

/** One bean at a desk. Its pose follows the lane's state. */
class LaneDesk {
    readonly view = new Container();

    private readonly bean = new Graphics();

    private readonly label: Text;

    private readonly screen = new Graphics();

    private phase = Math.random() * Math.PI * 2;

    constructor(private lane: Lane) {
        const desk = new Graphics().roundRect(-110, 0, 220, 28, 8).fill(0xa87b54);
        desk.roundRect(-96, 28, 18, 120, 6)
            .fill(0x8c6440)
            .roundRect(78, 28, 18, 120, 6)
            .fill(0x8c6440);
        this.label = new Text({
            style: {
                fill: 0x4a3b2f,
                fontFamily: "system-ui, sans-serif",
                fontSize: 26,
                fontWeight: "600",
            },
            text: lane.name,
        });
        this.label.anchor.set(0.5, 0);
        this.label.position.set(0, 160);
        this.view.addChild(this.bean, desk, this.screen, this.label);
        this.update(lane);
    }

    update(lane: Lane): void {
        this.lane = lane;
        const colour = lane.isEnabled ? laneColour(lane.name) : 0xc9c2b8;
        // The bean sits behind the desk with its face above the laptop.
        this.bean.clear().ellipse(0, -110, 62, 76).fill(colour);
        this.bean.circle(-20, -138, 7).circle(20, -138, 7).fill(0x2b2b2b);
        const screenColour = lane.state === "working" ? 0x9fe7b0 : 0x3b3b4f;
        this.screen.clear().roundRect(-50, -60, 100, 56, 8).fill(screenColour);
        this.view.alpha = lane.isEnabled ? 1 : 0.55;
    }

    tick(deltaSeconds: number): void {
        const speed = this.lane.state === "working" ? 6 : 1.6;
        this.phase += deltaSeconds * speed;
        const bounce = this.lane.state === "resting" ? 0 : Math.sin(this.phase) * 3;
        this.bean.y = this.lane.state === "working" ? -10 + bounce : bounce;
        this.bean.scale.y = this.lane.state === "resting" ? 0.92 : 1;
    }
}

/**
 * The PixiJS workshop. M0 draws the room and one bean per lane on live data, to prove the
 * renderer, the CSP and the frame budget on every OS; M1b ports the full preview.
 */
export class WorkshopScene {
    private readonly app = new Application();

    private readonly desks = new Map<string, LaneDesk>();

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
        state.lanes.forEach((lane, index) => {
            seen.add(lane.name);
            let desk = this.desks.get(lane.name);
            if (!desk) {
                desk = new LaneDesk(lane);
                this.desks.set(lane.name, desk);
                this.lanesLayer.addChild(desk.view);
            }
            desk.update(lane);
            desk.view.position.set(FIRST_DESK_X + index * DESK_SPACING, DESK_Y);
        });
        for (const [name, desk] of this.desks) {
            if (!seen.has(name)) {
                desk.view.destroy({ children: true });
                this.desks.delete(name);
            }
        }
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
        for (const desk of this.desks.values()) {
            desk.tick(deltaMilliseconds / 1000);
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
