#!/usr/bin/env node
/**
 * Large famous-character simulation (v4 guess-quality pass).
 * 100 famous real + 50 Bangladeshi + 100 famous fictional (anime incl.).
 * Usage: node scripts/simulate-famous.mjs [--soft] [--trace]
 * --soft: user answers probably/don't-know sometimes (seeded), like a
 *         real player who is unsure about some attributes.
 */
import { loadPool } from "./load-data.mjs";
import { Game, prepareData, matchState } from "../lib/engine.js";
import { questionText } from "../lib/questions.js";

const real = await loadPool("real");
const fictional = await loadPool("fictional");
const SOFT = process.argv.includes("--soft");
const TRACE = process.argv.includes("--trace");

let seed = 42;
const rand = () => {
  seed |= 0;
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};

function answerFor(state) {
  if (!SOFT) return state === 1 ? "yes" : state === 0 ? "no" : "dontKnow";
  if (state === -1) return "dontKnow";
  const r = rand();
  if (r < 0.08) return "dontKnow";
  if (r < 0.32) return state === 1 ? "probablyYes" : "probablyNo";
  return state === 1 ? "yes" : "no";
}

function play(prepared, target, pool) {
  const game = new Game(prepared, { maxQuestions: 30 });
  let guesses = 0;
  const trace = [];
  while (game.questionCount < 30) {
    const guess = guesses < 3 ? game.shouldGuess() : null;
    if (guess && game.questionCount >= 4) {
      guesses++;
      trace.push(`GUESS ${guess.person.nameEn}`);
      if (guess.person.index === target.index)
        return { found: true, q: game.questionCount, trace };
      game.markGuessWrong(guess.person.index);
      continue;
    }
    const q = game.nextQuestion();
    if (!q) break;
    const ans = answerFor(matchState(target, q.key));
    trace.push(
      `${game.questionCount + 1}. ${questionText(q.key, prepared.data, "en", pool)} -> ${ans}`
    );
    game.answer(q.key, ans);
  }
  const top = game.topCandidates(10);
  const rank = top.findIndex((c) => c.person.index === target.index) + 1;
  return {
    found: rank === 1,
    q: game.questionCount,
    rank: rank || null,
    top: top.slice(0, 3).map((c) => c.person.nameEn),
    trace,
  };
}

const REAL100 =
  "Lionel Messi|Cristiano Ronaldo|Neymar|Kylian Mbappé|Erling Braut Håland|Pelé|Diego Maradona|Zinedine Zidane|Ronaldinho|Mohamed Salah|Sachin Tendulkar|Virat Kohli|MS Dhoni|Rohit Sharma|Babar Azam|Kane Williamson|Steve Smith|AB de Villiers|Serena Williams|Roger Federer|Rafael Nadal|Novak Djokovic|Usain Bolt|Michael Phelps|Simone Biles|Muhammad Ali|Mike Tyson|LeBron James|Michael Jordan|Kobe Bryant|Stephen Curry|Tiger Woods|Lewis Hamilton|Shah Rukh Khan|Amitabh Bachchan|Salman Khan|Aamir Khan|Priyanka Chopra|Deepika Padukone|Ranbir Kapoor|Hrithik Roshan|Katrina Kaif|Alia Bhatt|Taylor Swift|Beyoncé|Shakira|Ed Sheeran|Justin Bieber|Ariana Grande|Billie Eilish|Bruno Mars|Eminem|Rihanna|Selena Gomez|Tom Cruise|Leonardo DiCaprio|Brad Pitt|Angelina Jolie|Dwayne Johnson|Robert Downey Jr.|Chris Hemsworth|Scarlett Johansson|Emma Watson|Johnny Depp|Barack Obama|Donald Trump|Joe Biden|Vladimir Putin|Narendra Modi|Xi Jinping|Angela Merkel|Nelson Mandela|Mahatma Gandhi|Winston Churchill|Abraham Lincoln|George Washington|Napoleon|Alexander the Great|Cleopatra|Julius Caesar|Albert Einstein|Isaac Newton|Marie Curie|Charles Darwin|Galileo Galilei|Nikola Tesla|Thomas Edison|Stephen Hawking|Alan Turing|Leonardo da Vinci|William Shakespeare|Pablo Picasso|Vincent van Gogh|Ludwig van Beethoven|Wolfgang Amadeus Mozart|Elon Musk|Bill Gates|Jeff Bezos|Mark Zuckerberg|Steve Jobs".split(
    "|"
  );
const BD50 =
  "Tamim Iqbal|Shakib Al Hasan|Mashrafe Bin Mortaza|Mushfiqur Rahim|Mahmudullah|Mustafizur Rahman|Litton Das|Taskin Ahmed|Shakib Khan|Jaya Ahsan|Pori Moni|Apu Biswas|Arifin Shuvoo|Asaduzzaman Noor|Sheikh Mujibur Rahman|Sheikh Hasina|Khaleda Zia|Muhammad Yunus|Begum Rokeya|Kazi Nazrul Islam|Rabindranath Tagore|Satyajit Ray|Humayun Ahmed|Zahir Raihan|Shamsur Rahman|Jasimuddin|Abul Hasan|Taslima Nasrin|Habib Wahid|Arfin Rumey|James|Ayub Bachchu|Runa Laila|Sabina Yasmin|Kumar Bishwajit|Fahmida Nabi|Samina Chowdhury|Nancy|Imran Mahmudul|Minar Rahman|Tahsan Rahman Khan|Chanchal Chowdhury|Mosharraf Karim|Nusrat Imrose Tisha|Siam Ahmed|Bidya Sinha Saha Mim|Mehazabien Chowdhury|Safa Kabir|Ziaul Faruq Apurba|Tanjin Tisha".split(
    "|"
  );
const FIC100 =
  "Naruto Uzumaki|Sasuke Uchiha|Sakura Haruno|Kakashi Hatake|Itachi Uchiha|Nagato|Might Guy|Rock Lee|Hinata Hyūga|Gaara|Madara Uchiha|Obito Uchiha|Monkey D. Luffy|Roronoa Zoro|Nami|Sanji|Tony Tony Chopper|Portgas D. Ace|Shanks|Goku|Vegeta|Gohan|Piccolo|Frieza|Ash Ketchum|Pikachu|Charizard|Light Yagami|L|Eren Yeager|Mikasa Ackerman|Levi Ackerman|Tanjirō Kamado|Nezuko Kamado|Zenitsu Agatsuma|Satoru Gojo|Yuji Itadori|Edward Elric|Ichigo Kurosaki|Doraemon|Nobita Nobi|Shinnosuke Nohara|Astro Boy|Saitama|Spider-Man|Batman|Superman|Wonder Woman|Iron Man|Captain America|Thor|Hulk|Black Widow|Hawkeye|Doctor Strange|Black Panther|Deadpool|Wolverine|The Joker|Harley Quinn|Harry Potter|Hermione Granger|Ron Weasley|Albus Dumbledore|Severus Snape|Lord Voldemort|Sherlock Holmes|James Bond|Darth Vader|Luke Skywalker|Yoda|Elsa|Anna|Mickey Mouse|Donald Duck|Goofy|Bugs Bunny|Tom Cat|Jerry Mouse|Homer Simpson|Bart Simpson|SpongeBob SquarePants|Patrick Star|Shrek|Po|Mario|Luigi|Link|Princess Zelda|Sonic the Hedgehog|Barbie|Gandalf|Frodo Baggins|Aragorn|Legolas|Bilbo Baggins|Winnie the Pooh|Cinderella|Snow White|Simba|Mufasa".split(
    "|"
  );

function run(prepared, names, label, pool) {
  let found = 0;
  let totalQ = 0;
  const problems = [];
  for (const name of names) {
    const target = prepared.people.find((p) => p.nameEn === name);
    if (!target) {
      problems.push(`${name}: NOT IN DATASET`);
      continue;
    }
    const r = play(prepared, target, pool);
    if (r.found) found++;
    totalQ += r.q;
    if (!r.found || r.q > 18) {
      problems.push(
        `${name}: ${r.found ? "found" : "MISSED rank " + r.rank} in ${r.q}q` +
          (r.top ? ` top=${r.top.join(",")}` : "")
      );
      if (TRACE) problems.push("  " + r.trace.join("\n  "));
    }
  }
  console.log(
    `${label}: ${found}/${names.length} found (${Math.round(
      (found / names.length) * 100
    )}%), avg ${(totalQ / names.length).toFixed(1)} questions`
  );
  for (const p of problems) console.log("  " + p);
  return { found, total: names.length, avg: totalQ / names.length };
}

console.log(
  `Mode: ${SOFT ? "soft answers" : "truthful"} | real ${real.people.length}, fictional ${fictional.characters.length}`
);
run(prepareData({ real }), REAL100, "Famous real 100", "real");
run(prepareData({ real }), BD50, "Bangladeshi 50", "real");
run(prepareData({ fictional }), FIC100, "Famous fictional 100", "fictional");
