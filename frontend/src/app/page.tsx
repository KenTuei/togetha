import { ArrowUpRight, CalendarDays, MapPin, Plus } from "lucide-react";

const upcomingPlans = [
  {
    date: "14",
    month: "JUN",
    title: "A little time outdoors",
    detail: "A day out with your favorite people",
    icon: MapPin,
  },
  {
    date: "20",
    month: "JUN",
    title: "Something to celebrate",
    detail: "A reason to bring everyone together",
    icon: CalendarDays,
  },
];

export default function Home() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <aside className="fixed inset-y-0 left-0 hidden w-64 border-r border-white/8 bg-sidebar px-6 py-7 lg:flex lg:flex-col">
        <a className="flex items-center gap-3 text-sm font-medium tracking-wide" href="#">
          <span className="flex size-8 items-center justify-center rounded-full bg-lime text-sm font-semibold text-black">
            t
          </span>
          togetha
        </a>
        <p className="mt-16 text-[10px] font-medium uppercase tracking-[0.2em] text-muted">
          Your space
        </p>
        <nav className="mt-4 space-y-1">
          <a className="flex items-center gap-3 rounded-md bg-white/8 px-3 py-2.5 text-sm text-white" href="#">
            <CalendarDays aria-hidden="true" size={16} />
            Overview
          </a>
        </nav>
        <div className="mt-auto border-t border-white/8 pt-5 text-xs text-muted">
          Good plans, together.
        </div>
      </aside>

      <div className="lg:pl-64">
        <header className="flex h-16 items-center justify-between border-b border-white/8 px-5 sm:px-8 lg:px-12">
          <p className="text-[10px] uppercase tracking-[0.2em] text-muted">Togetha / Overview</p>
          <span className="size-2 rounded-full bg-lime" aria-label="All systems ready" />
        </header>

        <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8 sm:py-16 lg:px-12">
          <section className="flex flex-col justify-between gap-8 border-b border-white/10 pb-10 sm:flex-row sm:items-end">
            <div>
              <p className="text-[10px] uppercase tracking-[0.22em] text-muted">A little more together</p>
              <h1 className="mt-4 max-w-xl font-serif text-4xl leading-tight tracking-tight sm:text-5xl">
                Make room for
                <br />
                <span className="text-lime">good plans.</span>
              </h1>
              <p className="mt-4 max-w-md text-sm leading-6 text-muted">
                Thoughtful gatherings start with a simple plan. Your next one is just around the corner.
              </p>
            </div>
            <button
              className="inline-flex w-fit items-center gap-2 rounded-md bg-lime px-4 py-2.5 text-xs font-medium text-black transition-colors hover:bg-lime/90"
              type="button"
              disabled
              title="Event creation will be added in a later phase."
            >
              <Plus aria-hidden="true" size={15} />
              Create an event
            </button>
          </section>

          <section aria-labelledby="upcoming-heading" className="pt-9">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-[10px] uppercase tracking-[0.2em] text-muted">On the horizon</p>
                <h2 id="upcoming-heading" className="mt-2 font-serif text-2xl">
                  Ideas for your first plans
                </h2>
              </div>
              <span className="hidden text-[10px] uppercase tracking-[0.16em] text-muted sm:inline">
                Your space is ready
              </span>
            </div>

            <div className="mt-6 grid gap-3 md:grid-cols-2">
              {upcomingPlans.map((plan) => (
                <article
                  className="group rounded-lg border border-white/10 bg-card p-5 transition-colors hover:border-white/20"
                  key={plan.title}
                >
                  <div className="flex items-start justify-between">
                    <div className="flex size-12 flex-col items-center justify-center rounded-md bg-white/5">
                      <span className="text-[8px] tracking-[0.16em] text-muted">{plan.month}</span>
                      <span className="font-serif text-lg leading-5">{plan.date}</span>
                    </div>
                    <plan.icon aria-hidden="true" className="text-muted transition-colors group-hover:text-lime" size={17} />
                  </div>
                  <h3 className="mt-8 font-serif text-xl">{plan.title}</h3>
                  <div className="mt-3 flex items-center justify-between">
                    <p className="text-xs text-muted">{plan.detail}</p>
                    <ArrowUpRight aria-hidden="true" className="text-muted" size={15} />
                  </div>
                </article>
              ))}
            </div>
            <p className="mt-4 text-[11px] leading-5 text-muted">
              These are just placeholders - your real events will appear here once event planning is built.
            </p>
          </section>

          <footer className="mt-16 border-t border-white/8 pt-5 text-[10px] uppercase tracking-[0.16em] text-muted">
            A calmer way to make plans
          </footer>
        </div>
      </div>
    </main>
  );
}
