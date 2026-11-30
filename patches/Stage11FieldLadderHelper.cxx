// Stage 11 Task 1: Real Calypso Controlled Field-Ladder Helper (L4 & L5)
// [CONTROLLED LADDER DIAGNOSTIC]
//
// Compiled against READ-ONLY mr_integration/run (zero edits to mr/integration).
// Invokes REAL Calypso components:
//   - FaserActsExtrapolationTool (EigenStepper, real FaserFieldTable_v2.root)
//   - SCT_DetectorManager & FaserSCT_ID (real FASERNU-04 wafer geometry)
//   - CircleFit::circleFit (Chernov-Taubin algebraic fit)
//   - Tracker::SegmentFitAlg & CircleFitTrackSeedTool (real L5 strip-quantized seeding)

#include "GeoPrimitives/GeoPrimitives.h"
#include "Acts/Definitions/Algebra.hpp"
#include "Acts/Definitions/TrackParametrization.hpp"
#include "Acts/EventData/ParticleHypothesis.hpp"
#include "Acts/EventData/TrackParameters.hpp"
#include "Acts/Surfaces/PlaneSurface.hpp"
#include "Acts/Utilities/VectorHelpers.hpp"
#include "CircleFit.h"
#include "CircleFitTrackSeedHelpers.h"
#include "FaserActsGeometry/FaserActsFrameTransforms.h"
#include "FaserActsGeometryInterfaces/IFaserActsExtrapolationTool.h"
#include "FaserActsGeometryInterfaces/IFaserActsTrackingGeometryTool.h"
#include "FaserActsToolInterfaces/ITrackSeedTool.h"
#include "GaudiKernel/Bootstrap.h"
#include "GaudiKernel/ISvcLocator.h"
#include "GaudiKernel/ThreadLocalContext.h"
#include "Identifier/Identifier.h"
#include "Identifier/IdentifierHash.h"
#include "StoreGate/StoreGateSvc.h"
#include "TrackerIdentifier/FaserSCT_ID.h"
#include "TrackerPrepRawData/FaserSCT_Cluster.h"
#include "TrackerPrepRawData/FaserSCT_ClusterCollection.h"
#include "TrackerPrepRawData/FaserSCT_ClusterContainer.h"
#include "TrackerPrepRawData/FaserSiWidth.h"
#include "TrackerReadoutGeometry/SCT_DetectorManager.h"
#include "TrackerReadoutGeometry/SiDetectorElement.h"
#include "TrackerSpacePoint/FaserSCT_SpacePointContainer.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

namespace {

constexpr double kCalypsoSeedConst = 0.3;
constexpr double kFakeOffsetMm = 30.0;

struct InputRay {
  int idx{0};
  double p{0.0};
  double q{1.0};
  double x1{0.0}, y1{0.0}, tx1{0.0}, ty1{0.0};
  double rMax3St{0.0};
  double bL4_3pt_rk4{0.0};
  double bL4_9pt_rk4{0.0};
  double bL4_green{0.0};
  double b4st_rk4{0.0};
  int valid4st_rk4{0};
  double b2st_12_rk4{0.0};
  double b2st_23_rk4{0.0};
};

struct DistSummary {
  std::size_t n{0};
  double mean{0}, sd{0}, q05{0}, q16{0}, median{0}, q84{0}, q95{0}, iqr68{0}, minv{0}, maxv{0};
};

DistSummary summarize(std::vector<double> vals) {
  DistSummary s;
  vals.erase(std::remove_if(vals.begin(), vals.end(),
                            [](double v) { return !std::isfinite(v); }),
             vals.end());
  s.n = vals.size();
  if (s.n == 0) return s;
  std::sort(vals.begin(), vals.end());
  auto quant = [&](double q) {
    const double pos = q * (s.n - 1);
    const std::size_t i = static_cast<std::size_t>(pos);
    const double f = pos - i;
    return (i + 1 < s.n) ? (vals[i] * (1.0 - f) + vals[i + 1] * f) : vals.back();
  };
  double sum = 0.0;
  for (double v : vals) sum += v;
  s.mean = sum / s.n;
  double vsum = 0.0;
  for (double v : vals) {
    const double d = v - s.mean;
    vsum += d * d;
  }
  s.sd = std::sqrt(vsum / s.n);
  s.minv = vals.front();
  s.maxv = vals.back();
  s.q05 = quant(0.05);
  s.q16 = quant(0.16);
  s.median = quant(0.50);
  s.q84 = quant(0.84);
  s.q95 = quant(0.95);
  s.iqr68 = 0.5 * (s.q84 - s.q16);
  return s;
}

nlohmann::json toJson(const DistSummary& s) {
  return {
      {"n", s.n},       {"mean", s.mean},   {"sd", s.sd},     {"q05", s.q05},
      {"q16", s.q16},   {"median", s.median}, {"q84", s.q84}, {"q95", s.q95},
      {"iqr68", s.iqr68}, {"min", s.minv},  {"max", s.maxv},
  };
}

std::vector<InputRay> loadRk4Csv(const std::string& path) {
  std::ifstream ifs(path);
  if (!ifs) throw std::runtime_error("Cannot open RK4 ray CSV: " + path);
  std::string line;
  std::getline(ifs, line);  // header
  std::vector<InputRay> out;
  while (std::getline(ifs, line)) {
    if (line.empty()) continue;
    std::stringstream ss(line);
    std::string tok;
    std::vector<double> cols;
    cols.reserve(28);
    while (std::getline(ss, tok, ',')) {
      cols.push_back(std::stod(tok));
    }
    if (cols.size() < 19) continue;
    InputRay r;
    r.idx = static_cast<int>(cols[0]);
    r.p = cols[1];
    r.q = cols[2];
    r.x1 = cols[3];
    r.y1 = cols[4];
    r.tx1 = cols[5];
    r.ty1 = cols[6];
    r.rMax3St = cols[7];
    r.bL4_3pt_rk4 = cols[12];
    r.bL4_9pt_rk4 = cols[13];
    r.bL4_green = cols[14];
    r.b4st_rk4 = cols[15];
    r.valid4st_rk4 = static_cast<int>(cols[16]);
    r.b2st_12_rk4 = cols[17];
    r.b2st_23_rk4 = cols[18];
    out.push_back(r);
  }
  return out;
}

class Stage11FieldLadderHelper {
 public:
  ToolHandle<IFaserActsExtrapolationTool> extrapTool{
      "FaserActsExtrapolationTool/Stage11FieldExtrapolator"};
  ToolHandle<ITrackSeedTool> seedTool{
      "CircleFitTrackSeedTool/Stage11L5SeedTool"};

  const TrackerDD::SCT_DetectorManager* detMgr{nullptr};
  const FaserSCT_ID* idHelper{nullptr};
  StoreGateSvc* evtStore{nullptr};

  bool rotated{true};
  std::array<double, 4> stationZ{};
  std::array<std::vector<const TrackerDD::SiDetectorElement*>, 4> stationElements;
  std::vector<InputRay> rays;
  std::vector<int> l5RayIndices;

  Stage11FieldLadderHelper(const std::string& rk4CsvPath, int nL5Rays) {
    if (extrapTool.retrieve().isFailure()) {
      throw std::runtime_error("Failed to retrieve Stage11FieldExtrapolator");
    }
    if (seedTool.retrieve().isFailure()) {
      throw std::runtime_error("Failed to retrieve Stage11L5SeedTool");
    }

    StoreGateSvc* detStore = nullptr;
    if (Gaudi::svcLocator()->service("DetectorStore", detStore).isFailure() || !detStore) {
      throw std::runtime_error("Failed to get DetectorStore");
    }
    if (Gaudi::svcLocator()->service("StoreGateSvc", evtStore).isFailure() || !evtStore) {
      throw std::runtime_error("Failed to get StoreGateSvc");
    }
    if (detStore->retrieve(detMgr, "SCT").isFailure() ||
        detStore->retrieve(idHelper, "FaserSCT_ID").isFailure()) {
      throw std::runtime_error("Failed to retrieve SCT_DetectorManager or FaserSCT_ID");
    }

    const auto& nomGctx = extrapTool->trackingGeometryTool()->getNominalGeometryContext();
    rotated = nomGctx.geometryRotation;

    std::array<int, 4> counts{};
    for (const auto* el : *detMgr->getDetectorElementCollection()) {
      if (!el) continue;
      const int st = idHelper->station(el->identify());
      if (st >= 0 && st < 4) {
        stationZ[st] += el->center().z();
        counts[st]++;
        stationElements[st].push_back(el);
      }
    }
    for (int st = 0; st < 4; ++st) {
      if (counts[st] > 0) stationZ[st] /= counts[st];
    }

    rays = loadRk4Csv(rk4CsvPath);
    // Select evenly spaced L5 rays within rMax3St <= 90 mm (clean active wafer acceptance)
    std::vector<int> eligible;
    eligible.reserve(rays.size());
    for (std::size_t i = 0; i < rays.size(); ++i) {
      if (rays[i].rMax3St <= 90.0) eligible.push_back(static_cast<int>(i));
    }
    const int target = std::min(nL5Rays, static_cast<int>(eligible.size()));
    l5RayIndices.reserve(target);
    for (int k = 0; k < target; ++k) {
      const std::size_t pick =
          (static_cast<std::size_t>(k) * eligible.size()) / static_cast<std::size_t>(target);
      l5RayIndices.push_back(eligible[pick]);
    }
  }

  Acts::BoundTrackParameters makeStartParams(
      const Acts::GeometryContext& gctx,
      const Acts::Vector3& posFaser,
      const Acts::Vector3& dirFaser,
      double pGeV,
      double q) const {
    auto surf = FaserActs::makeTargetPlaneSurface(posFaser.z(), rotated);
    const Acts::Vector3 posAct = FaserActs::toActiveFrame(posFaser, rotated);
    const Acts::Vector3 dirAct = FaserActs::toActiveFrame(dirFaser.normalized(), rotated);
    const auto lpRes = surf->globalToLocal(gctx, posAct);
    if (!lpRes.ok()) {
      throw std::runtime_error("globalToLocal failed on start target surface");
    }
    Acts::BoundVector mean = Acts::BoundVector::Zero();
    mean[Acts::eBoundLoc0] = lpRes.value()[0];
    mean[Acts::eBoundLoc1] = lpRes.value()[1];
    mean[Acts::eBoundPhi] = Acts::VectorHelpers::phi(dirAct);
    mean[Acts::eBoundTheta] = Acts::VectorHelpers::theta(dirAct);
    mean[Acts::eBoundQOverP] = q / pGeV;
    return Acts::BoundTrackParameters(
        surf, mean, std::nullopt, Acts::ParticleHypothesis::muon());
  }

  // Propagate from start parameters to zTarget plane; returns {ok, posFaser, dirFaser}
  struct PropResult {
    bool ok{false};
    Acts::Vector3 posF{0, 0, 0};
    Acts::Vector3 dirF{0, 0, 1};
    double pGeV{0.0};
  };

  PropResult propagateToZ(const EventContext& ctx,
                          const Acts::GeometryContext& gctx,
                          const Acts::BoundTrackParameters& start,
                          double zTarget,
                          Acts::Direction navDir = Acts::Direction::Forward) const {
    auto target = FaserActs::makeTargetPlaneSurface(zTarget, rotated);
    auto res = extrapTool->propagate(ctx, start, *target, navDir);
    if (!res) return {};
    PropResult pr;
    pr.ok = true;
    pr.posF = FaserActs::fromActiveFrame(res->position(gctx), rotated);
    pr.dirF = FaserActs::fromActiveFrame(res->direction(), rotated).normalized();
    pr.pGeV = res->absoluteMomentum();
    return pr;
  }

  // Run full L4 closure (18 on-axis benchmarks + all 10,000 rays) via real ACTS EigenStepper
  std::string runL4Closure(const std::string& outDir) const {
    const auto& ctx = Gaudi::Hive::currentContext();
    const auto gctx = extrapTool->trackingGeometryTool()->getGeometryContext(ctx).context();

    auto fit3And9 = [&](const std::vector<PropResult>& st, double pGeV) {
      std::vector<Amg::Vector3D> pts3, pts9;
      for (const auto& s : st) {
        Amg::Vector3D p(s.posF.x(), s.posF.y(), s.posF.z());
        Amg::Vector3D d(s.dirF.x(), s.dirF.y(), s.dirF.z());
        pts3.push_back(p);
        pts9.push_back(p);
        pts9.push_back(p - kFakeOffsetMm * d);
        pts9.push_back(p + kFakeOffsetMm * d);
      }
      const auto c3 = CircleFit::circleFit(CircleFit::CircleData(pts3));
      const auto c9 = CircleFit::circleFit(CircleFit::CircleData(pts9));
      const double b3 = pGeV / (kCalypsoSeedConst * 1e-3 * c3.r);
      const double b9 = pGeV / (kCalypsoSeedConst * 1e-3 * c9.r);
      return std::pair<double, double>{b3, b9};
    };

    // 1. On-axis benchmarks
    const std::vector<double> benchPs = {10, 20, 35, 50, 100, 200, 500, 1000, 3000};
    nlohmann::json benchArr = nlohmann::json::array();
    for (double p : benchPs) {
      for (double q : {1.0, -1.0}) {
        const Acts::Vector3 p1(0.0, 0.0, stationZ[1]);
        const Acts::Vector3 d1(0.0, 0.0, 1.0);
        const auto start = makeStartParams(gctx, p1, d1, p, q);
        PropResult s1{true, p1, d1, p};
        PropResult s2 = propagateToZ(ctx, gctx, start, stationZ[2], Acts::Direction::Forward);
        PropResult s3 = propagateToZ(ctx, gctx, start, stationZ[3], Acts::Direction::Forward);
        PropResult s0 = propagateToZ(ctx, gctx, start, stationZ[0], Acts::Direction::Backward);

        double b3 = std::numeric_limits<double>::quiet_NaN();
        double b9 = std::numeric_limits<double>::quiet_NaN();
        double b4st = std::numeric_limits<double>::quiet_NaN();
        double b2st12 = std::numeric_limits<double>::quiet_NaN();
        double b2st23 = std::numeric_limits<double>::quiet_NaN();
        if (s2.ok && s3.ok) {
          std::tie(b3, b9) = fit3And9({s1, s2, s3}, p);
          b2st12 = fit3And9({s1, s2}, p).second;
          b2st23 = fit3And9({s2, s3}, p).second;
          if (s0.ok) {
            b4st = fit3And9({s0, s1, s2, s3}, p).second;
          }
        }
        benchArr.push_back({
            {"p_GeV", p},
            {"q", q},
            {"bL4_acts_3pt_T", b3},
            {"bL4_acts_9pt_T", b9},
            {"b4st_acts_12pt_T", b4st},
            {"b2st_12_acts_6pt_T", b2st12},
            {"b2st_23_acts_6pt_T", b2st23},
        });
      }
    }

    // 2. Full 10,000-ray ACTS propagation & comparison vs RK4
    std::vector<double> bActs3_all, bActs9_all, ppmActsVsRk4_3, ppmActsVsRk4_9, ppmActsVsGreen;
    std::vector<double> bActs9_inner, bActs4st_all, bActs2st12_all, bActs2st23_all;
    int nSuccess = 0, nFail = 0;

    std::ofstream ofs(outDir + "/acts_l4_rays_10k.csv");
    ofs << "idx,p_GeV,q,rMax3St_mm,bActs_3pt_T,bActs_9pt_T,bRk4_3pt_T,bRk4_9pt_T,bGreen_T,"
        << "ppm_acts_vs_rk4_9pt,bActs_4st_T,bActs_2st12_T,bActs_2st23_T\n";
    ofs << std::setprecision(10);

    for (const auto& r : rays) {
      const Acts::Vector3 p1(r.x1, r.y1, stationZ[1]);
      const Acts::Vector3 d1 = Acts::Vector3(r.tx1, r.ty1, 1.0).normalized();
      const auto start = makeStartParams(gctx, p1, d1, r.p, r.q);
      PropResult s1{true, p1, d1, r.p};
      PropResult s2 = propagateToZ(ctx, gctx, start, stationZ[2], Acts::Direction::Forward);
      PropResult s3 = propagateToZ(ctx, gctx, start, stationZ[3], Acts::Direction::Forward);
      if (!s2.ok || !s3.ok) {
        ++nFail;
        continue;
      }
      ++nSuccess;
      const auto [b3, b9] = fit3And9({s1, s2, s3}, r.p);
      const double b12 = fit3And9({s1, s2}, r.p).second;
      const double b23 = fit3And9({s2, s3}, r.p).second;

      double b4st = std::numeric_limits<double>::quiet_NaN();
      if (r.valid4st_rk4) {
        PropResult s0 = propagateToZ(ctx, gctx, start, stationZ[0], Acts::Direction::Backward);
        if (s0.ok && std::hypot(s0.posF.x(), s0.posF.y()) <= 100.0) {
          b4st = fit3And9({s0, s1, s2, s3}, r.p).second;
        }
      }

      const double ppm3 = 1e6 * (b3 - r.bL4_3pt_rk4) / r.bL4_3pt_rk4;
      const double ppm9 = 1e6 * (b9 - r.bL4_9pt_rk4) / r.bL4_9pt_rk4;
      const double ppmG = 1e6 * (b3 - r.bL4_green) / r.bL4_green;

      if (r.rMax3St <= 100.0) {
        bActs3_all.push_back(b3);
        bActs9_all.push_back(b9);
        ppmActsVsRk4_3.push_back(ppm3);
        ppmActsVsRk4_9.push_back(ppm9);
        ppmActsVsGreen.push_back(ppmG);
        bActs2st12_all.push_back(b12);
        bActs2st23_all.push_back(b23);
        if (std::isfinite(b4st)) bActs4st_all.push_back(b4st);
      }
      if (r.rMax3St <= 60.0) {
        bActs9_inner.push_back(b9);
      }
      ofs << r.idx << "," << r.p << "," << r.q << "," << r.rMax3St << ","
          << b3 << "," << b9 << "," << r.bL4_3pt_rk4 << "," << r.bL4_9pt_rk4 << ","
          << r.bL4_green << "," << ppm9 << ","
          << (std::isfinite(b4st) ? b4st : 0.0) << "," << b12 << "," << b23 << "\n";
    }

    nlohmann::json out = {
        {"tag", "[CONTROLLED LADDER DIAGNOSTIC]"},
        {"geometry_rotation", rotated},
        {"station_centers_z_F_mm",
         {{"IFT_S0", stationZ[0]},
          {"S1", stationZ[1]},
          {"S2", stationZ[2]},
          {"S3", stationZ[3]}}},
        {"n_rays_input", rays.size()},
        {"n_rays_success", nSuccess},
        {"n_rays_fail", nFail},
        {"on_axis_benchmarks", benchArr},
        {"summary_r100",
         {
             {"bActs_3pt_T", toJson(summarize(bActs3_all))},
             {"bActs_9pt_T", toJson(summarize(bActs9_all))},
             {"ppm_acts_vs_rk4_3pt", toJson(summarize(ppmActsVsRk4_3))},
             {"ppm_acts_vs_rk4_9pt", toJson(summarize(ppmActsVsRk4_9))},
             {"ppm_acts_vs_green_3pt", toJson(summarize(ppmActsVsGreen))},
             {"bActs_4st_12pt_T", toJson(summarize(bActs4st_all))},
             {"bActs_2st_S1S2_6pt_T", toJson(summarize(bActs2st12_all))},
             {"bActs_2st_S2S3_6pt_T", toJson(summarize(bActs2st23_all))},
         }},
        {"summary_r60", {{"bActs_9pt_T", toJson(summarize(bActs9_inner))}}},
    };
    const std::string outPath = outDir + "/acts_l4_closure.json";
    std::ofstream jf(outPath);
    jf << out.dump(2) << "\n";
    return outPath;
  }

  // L5 Step A: Inject strip-quantized clusters for ray `eventIdx` across real SCT wafers
  int injectL5Clusters(int eventIdx) const {
    if (eventIdx < 0 || eventIdx >= static_cast<int>(l5RayIndices.size())) return 0;
    const auto& r = rays[l5RayIndices[eventIdx]];
    const auto& ctx = Gaudi::Hive::currentContext();
    const auto gctx = extrapTool->trackingGeometryTool()->getGeometryContext(ctx).context();

    const Acts::Vector3 p1(r.x1, r.y1, stationZ[1]);
    const Acts::Vector3 d1 = Acts::Vector3(r.tx1, r.ty1, 1.0).normalized();
    const auto start = makeStartParams(gctx, p1, d1, r.p, r.q);

    // Propagate to station centers first to get accurate local tangents at each station
    std::array<PropResult, 4> stRef;
    stRef[1] = PropResult{true, p1, d1, r.p};
    stRef[2] = propagateToZ(ctx, gctx, start, stationZ[2], Acts::Direction::Forward);
    stRef[3] = propagateToZ(ctx, gctx, start, stationZ[3], Acts::Direction::Forward);

    auto clusterCont =
        std::make_unique<Tracker::FaserSCT_ClusterContainer>(idHelper->wafer_hash_max());
    auto spCont = std::make_unique<FaserSCT_SpacePointContainer>(idHelper->wafer_hash_max());

    int nClustersCreated = 0;
    for (int st = 1; st <= 3; ++st) {
      if (!stRef[st].ok) continue;
      // Local straight-line step across the +/-32 mm station depth using real ACTS tangent
      // (or exact ACTS propagation per layer plane: let's propagate to exact layer z!)
      std::unordered_map<int, PropResult> layerProp;
      for (const auto* el : stationElements[st]) {
        const double zEl = el->center().z();
        const int zKey = static_cast<int>(std::llround(zEl * 10.0));
        auto it = layerProp.find(zKey);
        if (it == layerProp.end()) {
          const auto navDir = (zEl >= stationZ[1]) ? Acts::Direction::Forward
                                                   : Acts::Direction::Backward;
          it = layerProp.emplace(zKey, propagateToZ(ctx, gctx, start, zEl, navDir)).first;
        }
        const auto& pr = it->second;
        if (!pr.ok) continue;

        // Exact plane intersection with the tilted/aligned wafer surface
        const Amg::Vector3D nrm = el->normal();
        const Amg::Vector3D ctr = el->center();
        const Amg::Vector3D p0(pr.posF.x(), pr.posF.y(), pr.posF.z());
        const Amg::Vector3D u0(pr.dirF.x(), pr.dirF.y(), pr.dirF.z());
        const double denom = nrm.dot(u0);
        if (std::abs(denom) < 1e-6) continue;
        const double t = nrm.dot(ctr - p0) / denom;
        const Amg::Vector3D hitGlobal = p0 + t * u0;

        // Check active silicon wafer acceptance
        const Amg::Vector2D locTrue = el->localPosition(hitGlobal);
        if (!el->inDetector(locTrue, 0.0, 0.0).in()) continue;

        // Quantize to real 80 um strip center!
        const Identifier stripId = el->identifierOfPosition(locTrue);
        if (!stripId.is_valid()) continue;
        const Amg::Vector2D locQuant = el->rawLocalPositionOfCell(stripId);

        const IdentifierHash waferHash = el->identifyHash();
        auto lock = clusterCont->getWriteHandle(waferHash);
        if (lock.alreadyPresent()) continue;

        auto coll = std::make_unique<Tracker::FaserSCT_ClusterCollection>(waferHash);
        coll->setIdentifier(el->identify());

        const double pitch = el->phiPitch();
        const double len = el->length();
        Tracker::FaserSiWidth width(Amg::Vector2D(1.0, 1.0), Amg::Vector2D(pitch, len));
        Amg::MatrixX errMat(2, 2);
        errMat.setZero();
        errMat(0, 0) = (pitch * pitch) / 12.0;
        errMat(1, 1) = (len * len) / 12.0;
        std::vector<Identifier> rdoList{stripId};

        auto* cl = new Tracker::FaserSCT_Cluster(
            stripId, locQuant, rdoList, width, el, errMat);
        cl->setHashAndIndex(waferHash, 0);
        coll->push_back(cl);
        if (lock.addOrDelete(std::move(coll)).isSuccess()) {
          ++nClustersCreated;
        }
      }
    }

    if (evtStore->record(std::move(clusterCont), "Stage11L5_SCT_ClusterContainer").isFailure()) {
      throw std::runtime_error("Failed to record Stage11L5_SCT_ClusterContainer");
    }
    if (evtStore->record(std::move(spCont), "Stage11L5_SCT_SpacePointContainer").isFailure()) {
      throw std::runtime_error("Failed to record Stage11L5_SCT_SpacePointContainer");
    }
    return nClustersCreated;
  }

  // L5 Step B: Run real CircleFitTrackSeedTool after real SegmentFitAlg and read seed output
  std::string evalL5Seed(int eventIdx, int nClusters) {
    if (eventIdx < 0 || eventIdx >= static_cast<int>(l5RayIndices.size())) return "{}";
    const auto& r = rays[l5RayIndices[eventIdx]];
    nlohmann::json row = {
        {"ray_idx", r.idx},
        {"p_GeV", r.p},
        {"q", r.q},
        {"rMax3St_mm", r.rMax3St},
        {"bL4_9pt_rk4_T", r.bL4_9pt_rk4},
        {"n_clusters", nClusters},
        {"n_seeds", 0},
        {"has_seed", false},
    };
    if (seedTool->run({}, false).isFailure()) {
      return row.dump();
    }
    const auto initParams = seedTool->initialTrackParameters();
    if (!initParams || initParams->empty()) {
      return row.dump();
    }
    const auto& p0 = initParams->front();
    const double qop = p0.parameters()[Acts::eBoundQOverP];
    const double pSeed055 = (std::abs(qop) > 0.0) ? (1.0 / std::abs(qop)) : 0.0;
    const double qSeed = (qop >= 0.0) ? 1.0 : -1.0;
    // Since Stage11L5SeedTool uses SeedBFieldTesla = 0.55 T:
    //   pSeed055 = R_taubin * 0.3e-3 * 0.55  =>  R_taubin = pSeed055 / (0.3e-3 * 0.55)
    //   B_local  = p_truth / (0.3e-3 * R_taubin) = 0.55 * (p_truth / pSeed055)
    const double rTaubinMm = pSeed055 / (kCalypsoSeedConst * 1e-3 * 0.55);
    const double bLocal = (pSeed055 > 0.0) ? (0.55 * r.p / pSeed055) : 0.0;
    const double pSeed0473662 = pSeed055 * (0.473662 / 0.55);

    row["n_seeds"] = initParams->size();
    row["has_seed"] = true;
    row["q_seed"] = qSeed;
    row["r_taubin_mm"] = rTaubinMm;
    row["bL5_local_T"] = bLocal;
    row["p_seed_055_GeV"] = pSeed055;
    row["p_seed_0473662_GeV"] = pSeed0473662;
    row["res_055"] = pSeed055 / r.p - 1.0;
    row["res_0473662"] = pSeed0473662 / r.p - 1.0;
    return row.dump();
  }
};

}  // namespace

extern "C" {

void* stage11_ladder_create(const char* rk4CsvPath, int nL5Rays) {
  return new Stage11FieldLadderHelper(rk4CsvPath, nL5Rays);
}

const char* stage11_ladder_run_l4(void* handle, const char* outDir) {
  static thread_local std::string res;
  res = static_cast<Stage11FieldLadderHelper*>(handle)->runL4Closure(outDir);
  return res.c_str();
}

int stage11_ladder_inject_l5(void* handle, int eventIdx) {
  return static_cast<Stage11FieldLadderHelper*>(handle)->injectL5Clusters(eventIdx);
}

const char* stage11_ladder_eval_l5(void* handle, int eventIdx, int nClusters) {
  static thread_local std::string res;
  res = static_cast<Stage11FieldLadderHelper*>(handle)->evalL5Seed(eventIdx, nClusters);
  return res.c_str();
}

void stage11_ladder_delete(void* handle) {
  delete static_cast<Stage11FieldLadderHelper*>(handle);
}

}  // extern "C"
