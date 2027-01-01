<?php
/** Sends signed messages to xKiller Outpost. The key itself is never sent. */

namespace Paymenter\Extensions\Servers\Palworld;

/** Talks to the manager. The same file stands beside every module, only its namespace differs. */
class PalworldManager
{
    /** Seconds until an answer has to be there. */
    private const WAIT = 40;

    /** The plan of a product: its name, what it means, and what is usual. */
    public const PLAN = [
        'servers' => ['Servers', 'How many servers', 1],
        'players' => ['Players', 'Most players on each', 32],
        'people' => ['People', 'How many people they can invite', 5],
        'memory' => ['Memory', 'GB for each server, 0 for no limit', 0],
        'cores' => ['Cores', 'Processor cores for each server, 0 for all', 0],
        'disk' => ['Disk', 'GB for the world and its backups, 0 for no limit', 0],
        'backups' => ['Backups', 'How many are kept, 0 for no limit', 0],
    ];

    public function __construct(private string $strUrl, private string $strKey)
    {
    }

    /** The plan as numbers. What nobody filled in gets what is usual. */
    public static function plan(array $dicFrom): array
    {
        $dicPlan = [];
        foreach (self::PLAN as $strName => [, , $intUsual]) {
            $varValue = $dicFrom[$strName] ?? '';
            $dicPlan[$strName] = is_numeric($varValue) ? (int) $varValue : $intUsual;
        }
        return $dicPlan;
    }

    /** Sends one signed message and gives the answer. Throws with words a person can read. */
    public function ask(array $dicWhat): array
    {
        $strUrl = rtrim(trim($this->strUrl), '/');
        $strKey = trim($this->strKey);
        if ($strKey === '' || $strUrl === '') {
            throw new \RuntimeException('Fill in the address and the key.');
        }
        $strHost = (string) parse_url($strUrl, PHP_URL_HOST);
        $strWay = (string) parse_url($strUrl, PHP_URL_SCHEME);
        if ($strWay !== 'https' && !($strWay === 'http' && in_array($strHost, ['localhost', '127.0.0.1'], true))) {
            throw new \RuntimeException('The address has to start with https. Invitations must not travel in the open.');
        }
        // Every signature works once. Something random keeps two equal messages in one second apart.
        $strBody = json_encode($dicWhat + ['once' => bin2hex(random_bytes(8))], JSON_THROW_ON_ERROR | JSON_INVALID_UTF8_SUBSTITUTE);
        $strTime = (string) time();
        $strSeal = hash_hmac('sha256', "$strTime.$strBody", $strKey);

        $objCall = curl_init("$strUrl/shop/order");
        curl_setopt_array($objCall, [
            CURLOPT_POST => true,
            CURLOPT_POSTFIELDS => $strBody,
            CURLOPT_HTTPHEADER => ['Content-Type: application/json', "X-Palworld-Signature: t=$strTime,v1=$strSeal"],
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_CONNECTTIMEOUT => 10,
            CURLOPT_TIMEOUT => self::WAIT,
            // The key travels nowhere, but an invitation comes back. So the certificate has to be right.
            CURLOPT_SSL_VERIFYPEER => true,
            CURLOPT_SSL_VERIFYHOST => 2,
        ]);
        $varAnswer = curl_exec($objCall);
        $strProblem = curl_error($objCall);
        $intStatus = (int) curl_getinfo($objCall, CURLINFO_RESPONSE_CODE);
        if ($varAnswer === false) {
            throw new \RuntimeException("The control panel cannot be reached: $strProblem");
        }
        $dicSaid = json_decode((string) $varAnswer, true);
        if ($intStatus !== 200 || !is_array($dicSaid)) {
            throw new \RuntimeException(is_array($dicSaid) && isset($dicSaid['problem']) ? (string) $dicSaid['problem'] : "The control panel answered with $intStatus.");
        }
        return $dicSaid;
    }
}
