<?php
/** Sert l'image de couverture (colonne BLOB / BYTEA couverture_livre). */
require __DIR__ . '/config.php';
demarrer_session();
exiger_connexion();

$id = filter_var($_GET['id'] ?? '', FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
if ($id === false) {
    http_response_code(400);
    exit;
}

$st = bd()->prepare("SELECT encode(couverture_livre, 'base64') FROM livre WHERE id_livre = :id AND couverture_livre IS NOT NULL");
$st->execute([':id' => $id]);
$b64 = $st->fetchColumn();

if ($b64 === false || $b64 === null) {
    http_response_code(404);
    exit;
}

$donnees = base64_decode($b64, true);
if ($donnees === false) {
    http_response_code(500);
    exit;
}

if (strncmp($donnees, "\x89PNG", 4) === 0) {
    $type = 'image/png';
} elseif (strncmp($donnees, "\xFF\xD8\xFF", 3) === 0) {
    $type = 'image/jpeg';
} else {
    http_response_code(415);
    exit;
}

header('Content-Type: ' . $type);
header('Content-Length: ' . strlen($donnees));
header('Cache-Control: private, max-age=3600');
echo $donnees;
