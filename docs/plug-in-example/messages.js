/* Asks the site who is playing, and sends one of a few messages. */

const MESSAGES = [
  "The server restarts in 10 minutes. Please find a safe place.",
  "Boss fight in 5 minutes. Meet at the first tower.",
  "Welcome, everybody. The rules are in our Discord.",
];

const dicWaiting = new Map();
let intLast = 0;

/** Asks the site for something. The answer comes back as a message with the same number. */
function ask(strWhat, dicWith) {
  return new Promise((fncAnswer, fncProblem) => {
    intLast += 1;
    dicWaiting.set(intLast, { fncAnswer, fncProblem });
    parent.postMessage({ id: intLast, ask: strWhat, with: dicWith }, "*");
  });
}

/** Shows who is playing. */
function showPlayers(lstPlayers) {
  const strNames = lstPlayers.map((dicPlayer) => dicPlayer.name).join(", ");
  document.getElementById("who").textContent = strNames ? `Playing now: ${strNames}` : "Nobody is playing.";
}

/** Sends one message and says what came of it. */
async function send(strMessage) {
  const elmSaid = document.getElementById("said");
  try {
    await ask("say", { message: strMessage });
    elmSaid.textContent = "Sent.";
  } catch (objError) {
    elmSaid.textContent = objError.message;
  }
}

addEventListener("message", (objEvent) => {
  // Only the site around this page is believed.
  if (objEvent.source !== parent) return;
  const { id: intId, answer: varAnswer, problem: strProblem, news: strNews, what: varWhat } = objEvent.data;
  if (strNews === "players") showPlayers(varWhat);
  const dicOne = dicWaiting.get(intId);
  if (!dicOne) return;
  dicWaiting.delete(intId);
  if (strProblem) dicOne.fncProblem(new Error(strProblem));
  else dicOne.fncAnswer(varAnswer);
});

for (const strMessage of MESSAGES) {
  const btnSend = document.createElement("button");
  btnSend.textContent = strMessage;
  btnSend.addEventListener("click", () => send(strMessage));
  document.getElementById("buttons").append(btnSend);
}

ask("players").then((dicPlayers) => showPlayers(dicPlayers.now), (objError) => {
  document.getElementById("who").textContent = objError.message;
});
