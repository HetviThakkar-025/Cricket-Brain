"""Write the story text of a match with fixed templates (D-008).

No language model is used, so every number and name comes from the ball data.
The text says only what the data shows: no shot types, pitch or mood.
"""

from dataclasses import dataclass, field

NOT_A_TEAM_WICKET = "retired hurt"
SUPER_OVER = "super over"
# Words, not digits: the support check accepts every digit that is in the text.
ORDER_WORDS = ["first", "second", "third", "fourth", "fifth"]
WICKETS_IN_AN_INNINGS = 10
BALLS_PER_OVER = 6


@dataclass
class Chunk:
    """One piece of text that a search can return."""
    match_id: int
    kind: str                # 'match summary' or 'phase'
    title: str
    text: str
    innings_no: int | None = None
    phase: str | None = None
    player_ids: list = field(default_factory=list)  # everyone who took part


@dataclass
class Over:
    """One over, with the score when it began and when it ended."""
    number: int              # 1 to 20, as people say it
    phase: str
    runs_before: int
    wickets_before: int
    legal_balls_before: int
    balls: list = field(default_factory=list)
    runs_after: int = 0
    wickets_after: int = 0
    legal_balls_after: int = 0


# --- Small wording helpers ----------------------------------------------------

def count_text(number, word):
    """1 run, 2 runs."""
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


def join_names(names):
    """A; A and B; A, B and C."""
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def overs_text(legal_balls):
    """Cricket notation: 22 balls is 3.4."""
    return f"{legal_balls // BALLS_PER_OVER}.{legal_balls % BALLS_PER_OVER}"


# --- One ball -----------------------------------------------------------------

def describe_wicket(wicket):
    """For example: SK Raina caught by Q de Kock."""
    names = []
    for fielder in wicket["fielders"]:
        names.append(fielder["name"] + (" (substitute)" if fielder["is_substitute"] else ""))
    text = f"{wicket['player_out']} {wicket['kind']}"
    # A caught and bowled already names the catcher: it is the bowler.
    if names and wicket["kind"] != "caught and bowled":
        text += " by " + join_names(names)
    return text


def describe_ball(ball):
    """What happened on one ball, for example: SR Watson 1 (SR Watson run out)."""
    parts = []
    if ball["is_six"]:
        parts.append("six")
    elif ball["is_four"]:
        parts.append("four")
    elif ball["runs_batter"] > 0:
        parts.append(str(ball["runs_batter"]))

    for key, word in [("wides", "wide"), ("noballs", "no-ball"), ("byes", "bye"), ("legbyes", "leg bye")]:
        if ball[key] == 1:
            parts.append(word)
        elif ball[key] > 1:
            parts.append(count_text(ball[key], word))
    if ball["penalty"] > 0:
        parts.append(count_text(ball["penalty"], "penalty run"))
    if not parts:
        parts.append("no run")

    text = ball["batter"] + " " + " and ".join(parts)
    for wicket in ball["wickets"]:
        text += f" ({describe_wicket(wicket)})"
    return text


# --- Counting -----------------------------------------------------------------

def count_team_wickets(balls):
    """Every kind of dismissal counts except retired hurt."""
    total = 0
    for ball in balls:
        for wicket in ball["wickets"]:
            if wicket["kind"] != NOT_A_TEAM_WICKET:
                total += 1
    return total


def split_into_overs(balls):
    """Group the balls of one innings into overs with a running score.

    In a few shortened matches the powerplay ends in the middle of an over. The
    whole over then goes with its first ball, so that its runs are not split.
    """
    overs = []
    runs = wickets = legal_balls = 0
    for ball in balls:
        number = ball["over_index"] + 1
        if not overs or overs[-1].number != number:
            overs.append(Over(number, ball["phase"] or SUPER_OVER, runs, wickets, legal_balls))
        over = overs[-1]
        over.balls.append(ball)
        runs += ball["runs_total"]
        wickets += count_team_wickets([ball])
        legal_balls += 1 if ball["is_legal_ball"] else 0
        over.runs_after, over.wickets_after, over.legal_balls_after = runs, wickets, legal_balls
    return overs


def players_in(balls):
    """The ids of everyone who batted, bowled, got out or helped with a wicket."""
    ids = set()
    for ball in balls:
        ids.update([ball["batter_id"], ball["non_striker_id"], ball["bowler_id"]])
        for wicket in ball["wickets"]:
            ids.add(wicket["player_out_id"])
            ids.update(fielder["fielder_id"] for fielder in wicket["fielders"])
    return sorted(ids)


def batting_figures(balls):
    """{batter id: [name, runs, balls faced]}. Ids, because two players can share a name."""
    figures = {}
    for ball in balls:
        row = figures.setdefault(ball["batter_id"], [ball["batter"], 0, 0])
        row[1] += ball["runs_batter"]
        row[2] += 1 if ball["counts_as_ball_faced"] else 0
    return figures


def bowling_wickets(balls):
    """{bowler id: [name, wickets]}, only wickets that count for the bowler."""
    figures = {}
    for ball in balls:
        for wicket in ball["wickets"]:
            if wicket["is_bowler_wicket"]:
                row = figures.setdefault(ball["bowler_id"], [ball["bowler"], 0])
                row[1] += 1
    return figures


def top_scorers_text(balls, part=""):
    """The highest score, with every batter who shares it. Empty when nobody scored.

    part, such as " in these overs", says that this is not a whole innings.
    """
    figures = batting_figures(balls).values()
    best = max((runs for _, runs, _ in figures), default=0)
    if best == 0:
        return ""
    leaders = [f"{name} {runs} ({count_text(faced, 'ball')})" for name, runs, faced in figures if runs == best]
    return f"Most runs{part}: " + join_names(leaders) + "."


def wicket_takers_text(balls, team, part=""):
    """Every bowler with a wicket, most wickets first. team is the side that bowled."""
    figures = sorted(bowling_wickets(balls).values(), key=lambda row: -row[1])
    if not figures:
        return ""
    return f"Wickets for {team} bowlers{part}: " + join_names([f"{name} {wickets}" for name, wickets in figures]) + "."


# --- The chase ----------------------------------------------------------------

def balls_in_target(target_overs):
    """20.0 overs is 120 balls and 9.4 overs is 58, because .4 means four balls."""
    whole_overs = int(target_overs)
    extra_balls = int(round((target_overs - whole_overs) * 10))
    return whole_overs * BALLS_PER_OVER + extra_balls


def needed_text(match, innings, runs, legal_balls):
    """For example: 9 needed from 6 balls. Empty when it does not apply.

    With D/L the target may have changed during the innings, and the file has only
    the last one, so the text says nothing instead of something false.
    """
    if innings["target_runs"] is None or innings["target_overs"] is None or match["outcome_method"]:
        return ""
    runs_needed = innings["target_runs"] - runs
    balls_left = balls_in_target(innings["target_overs"]) - legal_balls
    if runs_needed <= 0 or balls_left <= 0:
        return ""
    return f"{runs_needed} needed from {count_text(balls_left, 'ball')}."


# --- Teams and super overs ----------------------------------------------------

def bowling_team(match, innings):
    """The side that is not batting. Without its name, a bowler was once put in the batting team."""
    return match["team2"] if innings["batting_team"] == match["team1"] else match["team1"]


def super_over_names(innings_list):
    """{innings number: name}. Only a match with more than one super over needs "first" and "second"."""
    numbers = [innings["innings_no"] for innings in innings_list if innings["is_super_over"]]
    if len(numbers) <= 2:
        return {number: SUPER_OVER for number in numbers}
    # Each super over is two innings, one for each team.
    return {number: f"{ORDER_WORDS[position // 2]} {SUPER_OVER}" for position, number in enumerate(numbers)}


# --- Titles and sentences -----------------------------------------------------

def match_title(match):
    stage = match["stage"]
    if stage is None:
        stage = f"match {match['match_number']}" if match["match_number"] else "league match"
    # Not strftime("%d"), which would write 05 May.
    date = f"{match['start_date'].day} {match['start_date']:%B %Y}"
    return f"IPL {match['season']} {stage}, {match['team1']} v {match['team2']}, {date}"


def last_super_over(super_overs):
    """The name of the super over that decided the match."""
    return list(super_overs.values())[-1] if super_overs else SUPER_OVER


def result_text(match, deciding_super_over=SUPER_OVER):
    if match["outcome_result"] == "no result":
        return "The match had no result."
    if match["outcome_result"] == "tie":
        text = "The match was tied."
        if match["super_over_winner"]:
            text += f" {match['super_over_winner']} won the {deciding_super_over}."
        return text
    if match["win_by_runs"]:
        margin = count_text(match["win_by_runs"], "run")
    else:
        margin = count_text(match["win_by_wickets"], "wicket")
    method = f" ({match['outcome_method']} method)" if match["outcome_method"] else ""
    return f"{match['winner']} won by {margin}{method}."


def score_text(runs, wickets):
    return f"{runs} all out" if wickets == WICKETS_IN_AN_INNINGS else f"{runs}/{wickets}"


# --- Chunks -------------------------------------------------------------------

def boundaries_text(balls):
    """Who hit how many fours and sixes: " RK Singh hit 5 sixes."."""
    text = ""
    for word, plural, key in [("four", "fours", "is_four"), ("six", "sixes", "is_six")]:
        hitters = [ball["batter"] for ball in balls if ball[key]]
        for name in dict.fromkeys(hitters):
            times = hitters.count(name)
            text += f" {name} hit a {word}." if times == 1 else f" {name} hit {times} {plural}."
    return text


def write_over(match, innings, over, is_last_over):
    """One line for an over. The last over of an innings is told ball by ball."""
    runs = over.runs_after - over.runs_before
    wickets = over.wickets_after - over.wickets_before
    # An injury can make two bowlers share an over; dict.fromkeys keeps the order.
    bowlers = join_names(list(dict.fromkeys(ball["bowler"] for ball in over.balls)))
    # "Last over" is what people ask for, so the words must be in the text.
    name = f"Over {over.number} (last over)" if is_last_over else f"Over {over.number}"
    line = f"{name}, bowled by {bowlers}: {count_text(runs, 'run')}"
    if wickets:
        line += f" and {count_text(wickets, 'wicket')}"
    line += "."

    if is_last_over:
        # Also said at the end of the over before, but there the model overlooked it.
        needed_at_start = needed_text(match, innings, over.runs_before, over.legal_balls_before)
        if needed_at_start:
            line += f" At the start of this over: {needed_at_start}"
        line += " Ball by ball: " + "; ".join(describe_ball(ball) for ball in over.balls) + "."
    line += boundaries_text(over.balls)
    if not is_last_over:
        for ball in over.balls:
            for wicket in ball["wickets"]:
                line += f" {describe_wicket(wicket)}."

    line += f" Score {score_text(over.runs_after, over.wickets_after)}."
    needed = needed_text(match, innings, over.runs_after, over.legal_balls_after)
    if needed and over.wickets_after < WICKETS_IN_AN_INNINGS:
        line += " " + needed
    return line


def write_phase(match, innings, overs, last_over, super_overs):
    """The chunk for one phase of one innings. super_overs comes from super_over_names."""
    phase = overs[0].phase
    first, last = overs[0], overs[-1]
    balls = [ball for over in overs for ball in over.balls]
    team = innings["batting_team"]
    bowlers_team = bowling_team(match, innings)

    if phase == SUPER_OVER:
        title = f"{match_title(match)}: {team} batting, {super_overs[innings['innings_no']]}"
    else:
        title = f"{match_title(match)}: {team} batting, innings {innings['innings_no']}, " \
                f"{phase} overs {first.number} to {last.number}"

    runs = last.runs_after - first.runs_before
    wickets = last.wickets_after - first.wickets_before
    opening = f"{team} batted and {bowlers_team} bowled. " \
              f"{team} scored {count_text(runs, 'run')} and lost {count_text(wickets, 'wicket')}, " \
              f"going from {score_text(first.runs_before, first.wickets_before)} " \
              f"to {score_text(last.runs_after, last.wickets_after)}."
    needed = needed_text(match, innings, first.runs_before, first.legal_balls_before)
    if needed:
        opening += " At the start: " + needed
    if last is last_over:
        opening += " " + result_text(match, last_super_over(super_overs)) if innings["target_runs"] is not None else ""

    lines = [opening]
    part = "" if phase == SUPER_OVER else " in these overs"
    for sentence in (top_scorers_text(balls, part), wicket_takers_text(balls, bowlers_team, part)):
        if sentence:
            lines.append(sentence)
    for over in overs:
        lines.append(write_over(match, innings, over, is_last_over=over is last_over))
    return Chunk(match["match_id"], "phase", title, "\n".join(lines), innings["innings_no"], phase,
                 players_in(balls))


def write_match_summary(match, innings_list):
    """The chunk that tells the whole match in a few sentences."""
    place = match["venue"]
    if match["city"] and match["city"] not in place:
        place += f", {match['city']}"
    super_overs = super_over_names(innings_list)
    lines = [f"Played at {place}. {result_text(match, last_super_over(super_overs))}"]
    if match["toss_winner"]:
        lines.append(f"{match['toss_winner']} won the toss and chose to {match['toss_decision']}.")
    for innings in innings_list:
        overs = split_into_overs(innings["balls"])
        if not overs:
            continue  # rain can end a match before an innings has a ball
        end = overs[-1]
        if innings["is_super_over"]:
            where = f" in the {super_overs[innings['innings_no']]}"
        else:
            where = f" in {overs_text(end.legal_balls_after)} overs"
        line = f"{innings['batting_team']} scored {score_text(end.runs_after, end.wickets_after)}{where}."
        wickets_text = wicket_takers_text(innings["balls"], bowling_team(match, innings))
        for sentence in (top_scorers_text(innings["balls"]), wickets_text):
            if sentence:
                line += " " + sentence
        lines.append(line)
    if match["player_of_match"]:
        lines.append(f"Player of the match: {match['player_of_match']}.")
    return Chunk(match["match_id"], "match summary", f"{match_title(match)}: match summary", "\n".join(lines),
                 player_ids=match["player_ids"])


def write_chunks(match, innings_list):
    """All the text for one match: the summary, then each phase in order."""
    chunks = [write_match_summary(match, innings_list)]
    super_overs = super_over_names(innings_list)
    for innings in innings_list:
        overs = split_into_overs(innings["balls"])
        phases = {}  # a dict keeps the phases in the order they were played
        for over in overs:
            phases.setdefault(over.phase, []).append(over)
        for phase_overs in phases.values():
            chunks.append(write_phase(match, innings, phase_overs, overs[-1], super_overs))
    return chunks
