package dev.hearthbound.world;

import dev.hearthbound.experiment.EventScenarios;
import dev.hearthbound.experiment.EventScheduler;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

/** Real file and scheduler contracts. The Forge cohorts verify native hook ordering separately. */
public final class CropReservationsTest {
    private static final UUID WORLD = UUID.fromString("fa4be0ad-1718-4c95-9e30-c9a06f62586d");
    private static final String CONTEXT = "b".repeat(64);
    private static final String EVIDENCE = "a".repeat(64);

    @FunctionalInterface
    private interface Operation { void run() throws IOException; }

    private static void refused(Operation op) throws IOException {
        try {
            op.run();
        } catch (IOException | IllegalStateException | IllegalArgumentException expected) {
            return;
        }
        throw new AssertionError("expected refusal");
    }

    private static void check(boolean condition, String msg) {
        if (!condition) throw new AssertionError(msg);
    }

    private static void ack(EventScheduler journal, long tick) throws IOException {
        var intent = journal.pending();
        check(intent != null && intent.executable(), "expected live PREPARE");
        journal.acknowledge(intent.transition().transitionId(), EventScheduler.Outcome.APPLIED, EVIDENCE, tick);
    }

    private static void ownership(Path root, EventScenarios.Scenario sham) throws IOException {
        var claim = new CropReservations(root, WORLD, CONTEXT, sham);
        var rival = new CropReservations(root, WORLD, "c".repeat(64), sham);
        var file = root.resolve("cf07-reservations");
        var journalPath = root.resolve("cf07-journal");
        refused(claim::requireFixture);
        claim.createFixture();
        byte[] initial = Files.readAllBytes(file);
        claim.createFixture();
        refused(rival::createFixture);
        check(Arrays.equals(initial, Files.readAllBytes(file)), "registration rewrote original owner");

        try (var journal = sham.createScheduler(journalPath, WORLD.toString());
             var unrelated = sham.createScheduler(root.resolve("other-journal"), WORLD.toString())) {
            refused(() -> claim.acquireTransition(journal));
            unrelated.poll(1200);
            refused(() -> claim.acquireTransition(unrelated));
            journal.poll(1200);
            refused(() -> rival.acquireTransition(journal));
            check(claim.acquireTransition(journal), "first grant not distinguished");
            byte[] active = Files.readAllBytes(file);
            check(!claim.acquireTransition(journal), "duplicate produced execution permission");
            refused(() -> claim.releaseTransition(journal));
            check(Arrays.equals(active, Files.readAllBytes(file)), "unsettled START ownership changed");
            ack(journal, 1200);
            journal.poll(1240);
            refused(() -> claim.releaseTransition(journal));
            ack(journal, 1240);
            ack(unrelated, 1200);
            unrelated.poll(1240);
            ack(unrelated, 1240);
            refused(() -> claim.releaseTransition(unrelated));
            refused(() -> rival.releaseTransition(journal));
            check(Arrays.equals(active, Files.readAllBytes(file)), "foreign release disturbed active claim");
            claim.releaseTransition(journal);
            byte[] ended = Files.readAllBytes(file);
            claim.releaseTransition(journal);
            refused(() -> claim.acquireTransition(journal));
            refused(rival::createFixture);
            check(Arrays.equals(ended, Files.readAllBytes(file)), "ENDED state regressed");
        }
        var reopened = new CropReservations(root, WORLD, CONTEXT, sham);
        check(reopened.state() == CropReservations.State.ENDED, "cold state lost");
        var corrupted = Files.readAllBytes(file);
        corrupted[0] ^= 1;
        Files.write(file, corrupted);
        refused(reopened::state);
        refused(reopened::createFixture);
        check(Arrays.equals(corrupted, Files.readAllBytes(file)), "corrupt evidence overwritten");
    }

    private static void crashBeforeAcquire(Path root, EventScenarios.Scenario sham) throws IOException {
        var claim = new CropReservations(root, WORLD, CONTEXT, sham);
        var path = root.resolve("cf07-journal");
        claim.createFixture();
        try (var owner = sham.createScheduler(path, WORLD.toString())) {
            owner.poll(1200);
        }
        try (var owner = sham.openScheduler(path, WORLD.toString())) {
            check(owner.pending().recoveryRequired(), "cold START became executable");
            refused(() -> claim.acquireTransition(owner));
            check(claim.state() == CropReservations.State.FIXTURE, "retroactive claim");
        }
    }

    private static void competingRegistrations(Path root, EventScenarios.Scenario sham) throws Exception {
        var first = new CropReservations(root, WORLD, "1".repeat(64), sham);
        var second = new CropReservations(root, WORLD, "2".repeat(64), sham);
        var start = new CountDownLatch(1);
        var pool = Executors.newFixedThreadPool(2);
        try {
            Future<Boolean> a = pool.submit(() -> attemptRegistration(start, first));
            Future<Boolean> b = pool.submit(() -> attemptRegistration(start, second));
            start.countDown();
            boolean won = a.get();
            check(won != b.get(), "contending registrations must have exactly one winner");
            (won ? first : second).requireFixture();
            refused((won ? second : first)::requireFixture);
        } finally {
            pool.shutdownNow();
        }
    }

    private static boolean attemptRegistration(CountDownLatch start, CropReservations claim) throws Exception {
        start.await();
        try {
            claim.createNewFixture();
            return true;
        } catch (java.nio.file.FileAlreadyExistsException conflict) {
            return false;
        }
    }

    private static void failedStart(Path root, EventScenarios.Scenario sham) throws IOException {
        var claim = new CropReservations(root, WORLD, CONTEXT, sham);
        claim.createNewFixture();
        try (var journal = sham.createScheduler(root.resolve("cf07-journal"), WORLD.toString())) {
            var start = journal.poll(1200);
            claim.acquireTransition(journal);
            journal.acknowledge(start.transition().transitionId(), EventScheduler.Outcome.FAILED, EVIDENCE, null);
            journal.poll(1240);
            ack(journal, 1240);
            refused(() -> claim.releaseTransition(journal));
            check(claim.state() == CropReservations.State.ACTIVE, "failed START released ownership");
        }
    }

    public static void main(String[] args) throws Exception {
        var config = EventScenarios.Config.fromBytes(Files.readAllBytes(Path.of(args[0])));
        var sham = EventScenarios.generate(config, 23001, EventScenarios.Mode.SHAM, "reservation-test");
        var tmp = Path.of(args[1]);
        competingRegistrations(Files.createTempDirectory(tmp, "competing-"), sham);
        failedStart(Files.createTempDirectory(tmp, "failed-"), sham);
        ownership(Files.createTempDirectory(tmp, "ownership-"), sham);
        crashBeforeAcquire(Files.createTempDirectory(tmp, "uncertain-"), sham);
        var none = EventScenarios.generate(config, 23001, EventScenarios.Mode.NO_EVENT, "empty-schedule");
        var root = Files.createTempDirectory(tmp, "no-event-");
        var claim = new CropReservations(root, WORLD, CONTEXT, none);
        claim.createFixture();
        try (var journal = none.createScheduler(root.resolve("cf07-journal"), WORLD.toString())) {
            refused(() -> claim.acquireTransition(journal));
            refused(() -> claim.releaseTransition(journal));
            check(claim.state() == CropReservations.State.FIXTURE && journal.receipts().isEmpty(), "no-event advanced");
        }
        System.out.println("PASS crop reservation identity, foreign inode, refusal, restart and no-event contracts");
    }
}
