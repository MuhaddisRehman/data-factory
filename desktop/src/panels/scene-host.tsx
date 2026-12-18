import { useRef, useState, useEffect } from "preact/hooks";

import { model, onEngineEvent } from "../state/store";
import { hasWebGl, WorkshopScene } from "../scene/workshop-scene";

/** Mounts the PixiJS scene, or says why the plain view is shown instead. */
export function SceneHost() {
    const hostRef = useRef<HTMLDivElement>(null);
    const sceneRef = useRef<WorkshopScene | null>(null);
    const [problem, setProblem] = useState(hasWebGl() ? "" : "no-webgl");

    useEffect(() => {
        if (problem || !hostRef.current) {
            return undefined;
        }
        const scene = new WorkshopScene();
        let isMounted = true;
        scene
            .mount(hostRef.current)
            .then(() => {
                if (isMounted) {
                    sceneRef.current = scene;
                    const state = model.peek().state;
                    if (state) {
                        scene.show(state);
                    }
                }
            })
            .catch(() => setProblem("init-failed"));
        const stopWatching = model.subscribe(current => {
            if (current.state && sceneRef.current) {
                sceneRef.current.show(current.state);
            }
        });
        const stopListening = onEngineEvent(event => sceneRef.current?.receive(event));
        return () => {
            isMounted = false;
            stopWatching();
            stopListening();
            sceneRef.current = null;
            scene.destroy();
        };
    }, [problem]);

    if (problem) {
        return (
            <div className="scene-fallback" role="note">
                This computer could not start the animated workshop, so it shows the plain view.
            </div>
        );
    }
    return <div className="scene" ref={hostRef} aria-hidden="true" />;
}
