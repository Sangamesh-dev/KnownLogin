// "How it works" has three parts. Each has its own address, so it can be linked and reloaded.
import { browserDemo } from "../edition";
import { Link } from "../router";
import { ChosenRules } from "./ChosenRules";
import { FollowLogin } from "./FollowLogin";
import { System } from "./System";

export const TABS: [path: string, name: string][] = [
  ["/how-it-works", "Follow a login"],
  ["/how-it-works/system", "The system"],
  ["/how-it-works/rules", "How we chose the rules"],
];

export function HowItWorks({ demo, address }: { demo: boolean; address: string }) {
  return (
    <div className="how">
      {browserDemo?.aboutFullApp}
      <nav className="tabs" aria-label="How it works">
        {TABS.map(([path, name]) => (
          <Link key={path} href={path} aria-current={path === address ? "page" : undefined}>
            {name}
          </Link>
        ))}
      </nav>
      {address === "/how-it-works" && <FollowLogin />}
      {address === "/how-it-works/system" && <System />}
      {address === "/how-it-works/rules" && <ChosenRules />}
      {demo && (
        <Link href="/" className="button main">
          Try the demo
        </Link>
      )}
      {address !== "/how-it-works/rules" && (
        <p className="owners">
          Logos belong to their owners and only show which tools KnownLogin uses. No endorsement is implied. Redis® is a
          registered trademark of Redis Ltd. Any rights therein are reserved to Redis Ltd.
        </p>
      )}
    </div>
  );
}
