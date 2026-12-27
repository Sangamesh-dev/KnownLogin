// What the "How it works" page shows. Tests compare the points and decisions with the real API.
import { RULES } from "./words";

export const LIMIT = 45;

/** In the order of models/live/rules.json. */
export const POINTS: [code: string, points: number][] = [
  ["NEW_COUNTRY", 40],
  ["FAILED_BURST", 25],
  ["NEW_DEVICE_TYPE", 20],
  ["NEW_NETWORK", 15],
  ["NEW_SOFTWARE", 15],
  ["NEW_IP", 10],
  ["UNUSUAL_HOUR", 5],
];

export type Place = "browser" | "api" | "redis" | "password" | "history" | "rules" | "points" | "allow" | "code" | "analyst";
export type Leg = `${Place} ${Place}`;
export type Tone = "good" | "careful" | "bad" | "plain";
export type Ending = "thief" | "user";

export interface Person {
  who: "Someone" | "Thief" | "Real user";
  has: string[];
}

export interface Step {
  at: Place;
  legs: Leg[]; // the arrows that the login takes in this step, in order
  say: string;
  ms: number; // at normal speed
  tone?: Tone;
  person?: Person;
  shows?: Partial<Record<Place, [text: string, tone?: Tone]>>; // stays until a later step changes it
}

export interface Example {
  title: string;
  start: string; // the first frame
  fired: string[];
  person: Person;
  steps: Step[];
  result?: string; // one line at the end, unless each ending has its own
  endings?: Record<Ending, { steps: Step[]; result: string }>;
}

export const RULES_STEP = 5;
export const RULE_MS = 900;

/** Every arrow of the diagram. */
export const LEGS: Leg[] = [
  "browser api",
  "api redis",
  "api password",
  "password history",
  "history rules",
  "rules points",
  "points allow",
  "points code",
  "code redis",
  "code allow",
  "code analyst",
  "allow analyst",
];

export const total = (fired: string[]) =>
  POINTS.reduce((sum, [code, points]) => sum + (fired.includes(code) ? points : 0), 0);

const tries: Step = {
  at: "api",
  legs: ["api redis"],
  say: "The API first checks that there were not too many tries.",
  ms: 2600,
  shows: { api: ["Not too many tries", "good"], redis: ["Counts the tries"] },
};

const newCountry: Example = {
  title: "New country",
  start: "Someone has the right password, but is it really them?",
  fired: ["NEW_COUNTRY", "NEW_NETWORK", "NEW_IP"],
  person: { who: "Someone", has: ["Right password"] },
  steps: [
    {
      at: "browser",
      legs: ["browser api"],
      say: "Someone logs in from Brazil with the right name and password.",
      ms: 2900,
      person: { who: "Someone", has: ["Right password", "In Brazil"] },
    },
    tries,
    {
      at: "password",
      legs: ["api password"],
      say: "The password is correct, and most websites would stop checking here.",
      ms: 2900,
      shows: { password: ["Correct", "good"] },
    },
    {
      at: "history",
      legs: ["password history"],
      say: "But all 40 earlier logins of this user came from Norway.",
      ms: 2700,
      shows: { history: ["40 logins, all from Norway"] },
    },
    { at: "rules", legs: ["history rules"], say: "Three of the seven rules fire, and each one adds points.", ms: 4300 },
    {
      at: "points",
      legs: ["rules points"],
      say: "The login gets 65 points, and from 45 we ask for a code.",
      ms: 2800,
      tone: "careful",
      shows: { points: ["Code needed", "careful"] },
    },
    {
      at: "code",
      legs: ["points code", "code redis"],
      say: "So nobody is signed in yet: the page asks for a 6-digit code.",
      ms: 3000,
      tone: "careful",
      shows: { code: ["Waiting", "careful"], redis: ["Keeps the request for 5 minutes"] },
    },
  ],
  endings: {
    thief: {
      result: "The thief had the right password and still didn't get in.",
      steps: [
        {
          at: "code",
          legs: [],
          say: "This thief has no code and stays out, but one who also stole the code would get in.",
          ms: 4600,
          tone: "careful",
          person: { who: "Thief", has: ["Right password", "No code"] },
          shows: { code: ["Nobody got in", "careful"] },
        },
        {
          at: "analyst",
          legs: ["code analyst"],
          say: "An analyst sees the rules that fired and marks it “Takeover”.",
          ms: 3200,
          shows: { analyst: ["Takeover", "bad"], redis: ["The request ran out"] },
        },
      ],
    },
    user: {
      result: "The real user needed one extra code.",
      steps: [
        {
          at: "allow",
          legs: ["code allow"],
          say: "The real user enters the right code, is signed in, and the login joins the history.",
          ms: 4200,
          tone: "good",
          person: { who: "Real user", has: ["Right password", "Right code"] },
          shows: {
            code: ["Right code", "good"],
            allow: ["Signed in", "good"],
            history: ["41 logins, one from Brazil"],
            redis: ["Keeps the session for 30 minutes"],
          },
        },
        {
          at: "analyst",
          legs: ["allow analyst"],
          say: "An analyst sees the rules that fired and marks it “Real user”.",
          ms: 3200,
          shows: { analyst: ["Real user", "good"] },
        },
      ],
    },
  },
};

const copiedDevice: Example = {
  title: "Copied device",
  start: "A thief copied the user's device. Will we notice?",
  fired: ["NEW_NETWORK", "NEW_IP"],
  person: { who: "Thief", has: ["Right password"] },
  steps: [
    {
      at: "browser",
      legs: ["browser api"],
      say: "The thief logs in from the same country with the right password.",
      ms: 3200,
      person: { who: "Thief", has: ["Right password", "In Norway", "Same device details"] },
    },
    tries,
    {
      at: "password",
      legs: ["api password"],
      say: "The stolen password is correct.",
      ms: 2200,
      shows: { password: ["Correct", "good"] },
    },
    {
      at: "history",
      legs: ["password history"],
      say: "All 40 earlier logins also came from Norway, on the same kind of device.",
      ms: 3200,
      shows: { history: ["40 logins, all from Norway"] },
    },
    { at: "rules", legs: ["history rules"], say: "Only two of the seven rules fire.", ms: 3400 },
    {
      at: "points",
      legs: ["rules points"],
      say: "The login gets 25 points, and we only ask for a code from 45.",
      ms: 3000,
      tone: "good",
      shows: { points: ["No code needed", "good"] },
    },
    {
      at: "allow",
      legs: ["points allow"],
      say: "The thief gets in without a code: we missed this one.",
      ms: 3800,
      tone: "bad",
      shows: {
        allow: ["Missed takeover", "bad"],
        history: ["41 logins, one by the thief"],
        redis: ["Keeps the session for 30 minutes"],
      },
    },
    {
      at: "analyst",
      legs: ["allow analyst"],
      say: "An analyst can still mark it “Takeover”, and that signs the thief out.",
      ms: 3800,
      shows: {
        analyst: ["Takeover", "bad"],
        history: ["40 logins, the thief's is out"],
        redis: ["The session is over"],
      },
    },
  ],
  result: "This thief got in. KnownLogin can't see a perfect copy.",
};

export const EXAMPLES = [newCountry, copiedDevice];

export const ENDINGS: Record<Ending, string> = { thief: "It's a thief", user: "It's really them" };

export const pathOf = (example: Example, ending: Ending): Step[] => [
  ...example.steps,
  ...(example.endings?.[ending].steps ?? []),
];

export const resultOf = (example: Example, ending: Ending) => example.endings?.[ending].result ?? example.result;

/** "New country 40, new IP address 10. Together 50." */
export function sum(fired: string[]): string {
  const parts = POINTS.filter(([code]) => fired.includes(code)).map(([code, points], at) => {
    const name = RULES[code]!;
    return `${at ? name[0]!.toLowerCase() + name.slice(1) : name} ${points}`;
  });
  return `${parts.join(", ")}. Together ${total(fired)}.`;
}

interface Box {
  name: string;
  role: string;
  does: string;
  why: string;
  fails: string;
}

export const BOXES: Record<Place, Box> = {
  browser: {
    name: "Browser",
    role: "The login page",
    does: "It shows the page and sends the name and password to the API. In this demo, the country and the device come from the example you pick.",
    why: "People need a page to log in on. It decides nothing, because a thief controls their own browser.",
    fails: "Nobody can log in from it, and nobody is let in by mistake.",
  },
  api: {
    name: "API",
    role: "Our server",
    does: "It leads every login through the steps, and it allows 10 tries per name and 20 per internet address each minute.",
    why: "All decisions are made in one place that a visitor cannot change.",
    fails: "Nobody can log in until it is back.",
  },
  redis: {
    name: "Redis",
    role: "Things that expire",
    does: "It holds the counts of tries for a minute, a request for a code for 5 minutes, and a session for 30 minutes.",
    why: "All of these must end on their own, and Redis deletes them when their time is up.",
    fails: "The API answers “Not available now” and signs nobody in.",
  },
  password: {
    name: "Password check",
    role: "Is it right?",
    does: "The API compares the password with the hash that Postgres keeps, using Argon2. Postgres never has the password itself.",
    why: "It takes equally long for a name that does not exist, so nobody can find out who has an account.",
    fails: "A wrong password is refused and saved. It gets no points, but several of them make a later login riskier.",
  },
  history: {
    name: "Login history",
    role: "Earlier logins",
    does: "It finds the user's earlier logins: which countries, providers, addresses and devices, and at what times.",
    why: "What is new for one person is normal for another.",
    fails: "Without Postgres nobody is signed in. On a very first login there is nothing to compare, so a user is let in without a code. That is a blind spot.",
  },
  rules: {
    name: "Seven rules",
    role: "What is new?",
    does: "Each rule looks for one unusual thing. They run inside Postgres, in the same query that reads the history.",
    why: "An analyst can see exactly which rules fired, and why.",
    fails: "A thief who copies the user's habits makes few rules fire, as in the example “Copied device”.",
  },
  points: {
    name: "Points",
    role: "45 or more needs a code",
    does: "The API adds the points of the rules that fired and compares the sum with 45.",
    why: "One new thing is common, but several new things at once are not.",
    fails: "Too few points let a thief in, and too many ask a real user for a code. Points never lock an account. An analyst's own login needs a code whatever its points.",
  },
  allow: {
    name: "Let in",
    role: "A session starts",
    does: "The API starts a session of 30 minutes, and the login joins the history.",
    why: "Most logins are real, and those people should notice nothing.",
    fails: "If it was a thief after all, marking the login as a takeover ends the session and takes the login out of the history.",
  },
  code: {
    name: "Ask for a code",
    role: "From their app",
    does: "The page asks for a 6-digit code from the user's authenticator app. Each code works only once.",
    why: "A stolen password alone is then not enough.",
    fails: "A thief who also has the code gets in. Five wrong codes in 15 minutes lock the account for 15 minutes.",
  },
  analyst: {
    name: "Analyst review",
    role: "A person decides",
    does: "An analyst opens the login, sees the rules that fired, and marks it “Real user” or “Takeover”.",
    why: "Points only say what is unusual. A person can find out what really happened.",
    fails: "Until someone looks, the login stays as the points and the code left it.",
  },
};
