# List of common source files shared among executables.
set(LIB_SOURCES
    firstfit.cpp
    vl2_topology.cpp
    fat_tree_topology.cpp
    bcube_topology.cpp
    connection_matrix.cpp
    oversubscribed_fat_tree_topology.cpp
    shortflows.cpp
    multihomed_fat_tree_topology.cpp
    star_topology.cpp
    fat_tree_switch.cpp
    dragon_fly_topology.cpp
    generic_topology.cpp
)

# Create static library
add_library(htsim_dc STATIC ${LIB_SOURCES})
target_include_directories(htsim_dc PUBLIC ${PROJECT_SOURCE_DIR}) 
target_include_directories(htsim_dc PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}) 

# -------------------------------
# Executable Definitions
# -------------------------------
# List of Executables and Their Main Source Files.
add_executable(htsim_tcp main_tcp.cpp)
set_property(TARGET htsim_tcp PROPERTY EXCLUDE_FROM_ALL TRUE)

add_executable(htsim_ndp main_ndp.cpp)
set_property(TARGET htsim_ndp PROPERTY EXCLUDE_FROM_ALL TRUE)

add_executable(htsim_roce main_roce.cpp)
set_property(TARGET htsim_roce PROPERTY EXCLUDE_FROM_ALL TRUE)

add_executable(htsim_swift main_swift.cpp)
set_property(TARGET htsim_swift PROPERTY EXCLUDE_FROM_ALL TRUE)

add_executable(htsim_hpcc main_hpcc.cpp)
set_property(TARGET htsim_hpcc PROPERTY EXCLUDE_FROM_ALL TRUE)

add_executable(htsim_eqds main_eqds.cpp)
set_property(TARGET htsim_eqds PROPERTY EXCLUDE_FROM_ALL TRUE)

add_executable(htsim_uec main_uec.cpp)

# -------------------------------
# Linking Executables with Libraries
# -------------------------------
set (ALL_EXECUTABLES
    htsim_tcp
    htsim_ndp
    htsim_roce
    htsim_swift
    htsim_hpcc
    htsim_eqds
    htsim_uec
)
foreach(EXECUTABLE ${ALL_EXECUTABLES})
    # Link each executable with the 'htsim' library defined in the parent directory.
    target_link_libraries(${EXECUTABLE} PRIVATE htsim_dc)
    target_link_libraries(${EXECUTABLE} PRIVATE htsim)
    # Add a post-build command to explicitly remove and recreate the symlink for all previous executables.
    add_symlink_target(${EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR})
endforeach()

# The PCM algorithm handlers (pcm/algorithms), linked as object files so that
# their self-registration is kept.
target_link_libraries(htsim_uec PRIVATE htsim_pcm_algorithms)

if ( ENABLE_TESTS )
    # PCM ports of built-in algorithms must send exactly like the originals.
    add_test(NAME pcm_exact_match COMMAND ${CMAKE_CURRENT_SOURCE_DIR}/pcm_exact_match.sh)
    set_tests_properties(pcm_exact_match PROPERTIES LABELS "integration" TIMEOUT 300)
    # PCM flow groups share one CCC and window.
    add_test(NAME pcm_groups_check COMMAND ${CMAKE_CURRENT_SOURCE_DIR}/pcm_groups_check.sh)
    set_tests_properties(pcm_groups_check PROPERTIES LABELS "integration" TIMEOUT 300)
    # The PCM evaluation: metrics, scenario matrices, and two short runs.
    add_test(NAME pcm_eval_check COMMAND ${CMAKE_CURRENT_SOURCE_DIR}/pcm_eval_test.py)
    set_tests_properties(pcm_eval_check PROPERTIES LABELS "integration" TIMEOUT 300)
    add_test(NAME pcm_sweep_check COMMAND ${CMAKE_CURRENT_SOURCE_DIR}/pcm_sweep_test.py)
    set_tests_properties(pcm_sweep_check PROPERTIES LABELS "unit")
endif()

